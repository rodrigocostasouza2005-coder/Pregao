# CHANGELOG — PREGÃO

## 2026-12-07 — Universo curado expandido para além do Ibovespa (IBrA)

Pedido do Rodrigo: `config.IBOVESPA_SETORES` (85 tickers/21 setores) é o
universo "curado" usado em quase todo o app (classificação setorial,
guard de setor financeiro, classificação commodity/growth do DCF,
comparáveis setoriais do radar, universo do Comitê noturno) - mas cobria
só o Ibovespa, deixando fora ações reais da B3 fora do índice. Exemplo
concreto dado: Track & Field (TFCO4), listada na B3, nunca esteve no
Ibovespa.

- **Critério escolhido (objetivo, não ad-hoc)**: IBrA (Índice Brasil
  Amplo), índice real mantido pela B3 - confirmado via chamada real ao
  mesmo endpoint público já usado por `data/ibovespa.py`
  (`GetPortfolioDay`, `index=IBRA`), coletado em 2026-12-07. IBrX 100
  (`index=IBXX`) foi testado primeiro (sugestão inicial do pedido) e
  confirmado como **superset exato do Ibovespa, mas SEM TFCO4** (só as
  100 ações mais negociadas) - por isso o IBrA foi escolhido no lugar:
  é um índice real e mais amplo da B3 (148 tickers, superset estrito
  confirmado do IBrX 100), e inclui TFCO4 sem precisar de nenhum
  critério inventado pra "caber" o exemplo.
- **65 tickers novos** adicionados (IBrA menos os que já estavam
  cobertos), cada um confirmado via yfinance real (nome da empresa +
  setor/indústria do provedor como referência cruzada) antes de entrar -
  zero falha de resolução. Todos classificados nos 21 rótulos de setor
  já existentes (nenhum rótulo novo criado, pra não quebrar nada que
  itera um conjunto fixo de setores). `TFCO4` entrou como `"Varejo"`
  (mesmo precedente de ALPA4/AZZA3/CEAB3/VIVA3).
- **Regressão testada com dado real**: suíte completa (3260 testes) sem
  nenhuma falha. Checado também, com execução real (não só leitura de
  código): `valuation_setorial.metodo_adequado` roteia corretamente os
  novos bancos/seguradora/financeira (ABCB4/IRBR3/BRBI11) pro P/VP
  Gordon e os novos commodity (CBAV3/UNIP6) e growth (TFCO4) pro
  `TETO_MACRO_COMMODITY`/`TETO_MACRO_GROWTH`; `radar.py:comparaveis_setor`
  agora encontra 17 pares reais de Varejo pra TFCO4 (antes: nenhum,
  "ticker sem setor cadastrado"). `web/contratos/ibovespa.json`
  reexportado (`scripts/exportar_contratos_web.py`).
- **Custo do Comitê noturno (achado, não mudança de código)**:
  `jobs/comite_noturno.py` NÃO usa `IBOVESPA_SETORES` pra decidir
  quantos/quais tickers processar por noite - o universo da rodada é
  watchlists dos usuários ∪ carteiras recomendadas vigentes (Itaú/
  Genial/Safra), sempre limitado a `LIMITE_TICKERS_RODADA = 20` por
  rodada, independente do tamanho de `IBOVESPA_SETORES`. Expandir o
  dict não aumenta o custo/escala do job noturno - só faz com que um
  ticker novo (ex: TFCO4), SE entrar numa watchlist ou carteira
  recomendada, receba classificação setorial correta em vez de cair em
  "Outros"/sem guard de setor financeiro.

## 2026-11-16 — CARTEIRA RECOMENDADA: ALPA4 "não classificado" + auditoria de dados/formatação

Investigação de 2 problemas reais reportados pelo Rodrigo direto da tela de produção (4 ativos: PETR4, ALPA4, EMBJ3, VIVA3, todos COMPRA/ALTA confiança).

- **ALPA4 "não classificado" (corrigido)**: causa raiz confirmada — ALPA4
  (Alpargatas/Havaianas) simplesmente nunca tinha entrada em
  `config.IBOVESPA_SETORES` (não era problema de sufixo de ticker nem de
  fonte de dado). Adicionado como `"Varejo"`, mesma categoria de AZZA3
  (Arezzo&Co, mesmo segmento calçados/vestuário) e consistente com
  `data/news_setores.py`, que já agrupa ALPA4 junto de AZZA3/CEAB3/VIVA3
  no setor VAREJO. `web/contratos/ibovespa.json` reexportado
  (`scripts/exportar_contratos_web.py`).
- **EMBJ3 sem Preço Ref./Preço-alvo/Retorno (investigado, não é bug de
  código)**: cotação via yfinance testada em tempo real pra EMBJ3 e
  funciona normalmente (não é problema de lookup de ticker, nem resquício
  do antigo EMBR3). O caminho que propaga preço pro `sinal_comite`
  (`data/coordenador_central/consolidacao.py`) é idêntico pra todos os
  tickers. Explicação mais provável, sem acesso a credenciais reais do
  Supabase nesta sessão pra confirmar: a análise CONCLUIDA mais recente
  de EMBJ3 é anterior à propagação de preço pro `sinal_comite` (achado
  real documentado no próprio código, 2026-11-11) e/ou o Model Builder
  nunca recebeu premissas de DCF pra esse ticker (gap conhecido,
  documentado, não um bug) — ambas causas legítimas de ausência honesta
  de dado, não um valor a inventar. Teste de regressão adicionado
  documentando que `_extrair_sinal`/`_preco_alvo_e_metodo`/`_cenarios`
  degradam graciosamente (nunca lançam, nunca inventam número) quando o
  `sinal_comite` persistido não tem os campos de preço.
- **Formatação da tela (`ui/carteira_recomendada_tab.py`)**: revisão
  completa — alinhamento de colunas, uso de `numero_financeiro_html`/
  `variacao_html`/`painel-titulo` (`ui/design_system.py`) e fallback de
  valor ausente já consistentes com o resto do app; nenhum HTML malformado
  encontrado. Nada corrigido aqui por não haver problema real (não
  validado visualmente via Playwright nesta sessão).

## 2026-11-02 — Responsividade touch real (iPad/celular): sidebar, botões, checkbox e modal

- **Causa raiz**: o breakpoint da sidebar (`style.css`) usava só LARGURA
  (`>640px`) pra decidir "empurra o conteúdo" vs "sobrepõe" - qualquer iPad
  caía do lado desktop mesmo sem mouse, deixando o conteúdo principal
  espremido. Trocado pro critério correto: capacidade de input
  (`hover:hover`/`pointer:fine` = mouse real; `hover:none`/`pointer:coarse`
  = touch, sempre overlay).
- **Botão de fechar a sidebar** ficava `visibility:hidden` até hover do
  mouse - impossível de tocar. Revelado sempre em touch.
- **Alvos de toque**: botões, checkbox/toggle e subnav abaixo de 44px de
  altura (auditoria sistemática via Playwright) corrigidos em touch, sem
  alterar a densidade visual em desktop.
- **Modal de notícia**: botão de fechar (`aria-label="Close"`, nativo do
  `st.dialog`) aumentado de 18px pra 42px de área de toque.
- Validado com touch real (Playwright, `has_touch=True`) em 7 combinações:
  iPad retrato/paisagem, celular retrato/paisagem, desktop com mouse.
  CSS-only, suíte completa 1961 passed, zero regressão. Ver `PROGRESSO.md`
  pro relato completo.

## 2026-10-30 — Reformulação visual institucional (Visão Geral, Research, Radar, Análises)

Pedido explícito do Rodrigo para evoluir o terminal (identidade preta/grafite/âmbar já validada) sem virar dashboard genérico - auditoria de código concreta antes de cada mudança, gaps reais fechados (não cosmética solta). PR #200.

- **VISÃO GERAL**: gráfico principal deixa de ser Ibovespa fixo só-linha -
  ganha seleção de ativo (IBOVESPA + watchlist), candle real e volume,
  via `ui/graficos.py:renderizar_grafico_preco` (extraído da lógica que só
  existia, duplicada, em ANÁLISES › Empresas - agora componente único).
  "Destaques do dia" volta a abrir o card de resumo por IA ao clicar na
  manchete (achado reportado pelo Rodrigo testando o app - antes linkava
  direto pra fonte). Watchlist/"Mais Negociados" ganham ticker clicável e
  volume financeiro.
- **RESEARCH**: watchlist + Research Radar, antes empilhados em largura
  total, viram grade lado a lado. Tickers clicáveis.
- **RADAR**: achado real - 4 das 5 seções (Valuation Radar, Catalisadores,
  Risco da Carteira, Research com Evidências) abriam fechadas por padrão,
  fazendo a aba parecer vazia no 1º carregamento. Passam a abrir
  expandidas (leitura passiva); só Copiloto de Research (sob demanda)
  continua fechado.
- **ANÁLISES**: fluxo de caixa livre (gap real - não existia nenhum campo
  de caixa no projeto) adicionado via `data/prices.py:obter_indicadores`
  (mesmo `tk.info` já buscado, zero requisição nova; validado contra
  PETR4 real). Bug real corrigido no processo:
  `config.formatar_valor_mercado` não compactava valor negativo (comum
  em fluxo de caixa de empresa em expansão).
- **Auditoria (sem mudança)**: Macro, Setores, Notícias e Morning Call já
  estavam consistentes com o padrão institucional - não mexidos.
- **Testes**: validação visual real via Playwright (harness isolado, fora
  de `app.py`/`auth.py`) em Visão Geral/Research/Radar - achou e corrigiu
  1 bug real (badge de notícia sobrepondo botão da manchete), invisível a
  teste automatizado. Suíte completa sem regressão.

## 2026-10-30 — RADAR X: inteligência social do X integrada (conector desligado, sem credencial)

- **Novo**: subaba RESEARCH › Radar X (`ui/research_tab.py`,
  `ui/navegacao.py`) e pacote `data/x_radar/` (universo configurável,
  classificação via Groq/`data/ia_cache.py`, relevância/credibilidade
  explicáveis, cruzamento com `cobertura_cruzada_casas`/`obter_noticias`,
  persistência em `sql/x_radar.sql`). `jobs/coordenador.py` ganhou uma 3ª
  rotina independente (`radar_x`).
- **`data/x_signals.py`** (FASE 4 da auditoria 2026-10-09) ganhou conector
  real (paginação/dedup/rate-limit/validação de credencial), mas
  **permanece desligado**: não existe `X_BEARER_TOKEN` configurado em
  nenhum ambiente do projeto. Custo/plano necessário documentado em
  `docs/x-radar-inteligencia-social-20261030.md` - nenhuma coleta real
  simulada. Ver `PROGRESSO.md` 2026-10-30 pro relato completo.
- **Testes**: +59 (pacote `data/x_radar/` + conector) - suíte completa
  1728 passed, zero regressão.

## 2026-10-24 — Remoção da aba MARKET MAKERS + reformulação do Morning Call

- **Remoção**: área própria "MARKET MAKERS" (`ui/navegacao.py`) e sua tela
  (`ui/market_makers_tab.py`) saíram da navegação e do app - redundante com
  o conteúdo já reorganizado dentro do Morning Call (ver abaixo) e do RADAR.
  `data/market_makers.py` (fachada compartilhada com RADAR e Morning Call)
  **não foi tocado** - continua em uso pelos dois. Testes: removido
  `tests/test_market_makers_tab_ui.py` (UI exclusiva da aba);
  `tests/test_market_makers.py` (camada de dados) permanece.
- **Morning Call**: a seção que misturava mudança de tese/research,
  catalisador de calendário e alerta de qualidade num único bloco rotulado
  "MARKET MAKERS — CATALISADORES E RISCOS" (rótulo que ficaria órfão com a
  aba removida) virou duas seções: **TESES E RECOMENDAÇÕES DE RESEARCH**
  (casa, ativo, tese resumida, data e link da fonte - um card por mudança
  de tese/CVM) e **CATALISADORES E ALERTAS — ATIVOS EM COBERTURA**
  (eventos de calendário + alertas de qualidade dos indicadores). As duas
  distinguem falha de coleta (`market_makers is None`) de ausência legítima
  de conteúdo (listas vazias) - mensagens diferentes pro leitor. Cabeçalho
  da edição ganhou um status em pílula (ENVIADA/FALHA_ENVIO), mesmas cores
  `--alta`/`--baixa` do resto do app. Nenhuma mudança na geração/PDF/e-mail/
  agendamento/preferências (tudo em `data/morning_call_editorial.py`,
  `jobs/morning_call*.py`, `data/morning_call_historico.py` - reaproveitados
  sem alteração). Testes: `tests/test_morning_call_tab_ui.py` (+3 casos);
  `tests/test_navegacao.py` ajustado pra 1 área a menos.

## 2026-10-23 (4) — Fallback persistente de indicadores + validação real de equity research

**Incidente investigado** (todos os 15 ativos da watchlist com "indisponível
agora" em P/L/P-VP/DY/ROE/etc, cotação funcionando normalmente): sem acesso a
logs de produção nesta sessão - diagnóstico feito por auditoria de código,
não confirmado contra o log real do incidente. Causa mais provável
identificada com certeza de código: `data/prices.py:_ultimo_indicadores_valido`
(fallback de indicadores) é `@st.cache_resource` - vive só na MEMÓRIA do
processo Streamlit, e Streamlit Community Cloud reinicia o container a cada
push pra `main` (este projeto fez várias dessas hoje). Se o Yahoo Finance
estiver bloqueando `tk.info` (`.info` - bloqueio já documentado, específico
de IP de datacenter, diferente do endpoint de cotação que continua
respondendo) bem depois de um restart, TODOS os tickers ficam sem nenhum
valor-base pra cair de volta, mesmo tendo funcionado minutos antes do
deploy - exatamente o sintoma relatado.

- **Fix** (`sql/indicadores_fallback.sql` + `data/prices.py`): o último
  indicadores válido de cada ticker agora também é persistido no Supabase
  (`_salvar_fallback_persistido`, melhor esforço, só numa coleta
  REALMENTE bem-sucedida) - quando a coleta de agora falha E o fallback em
  memória também está vazio (cenário do incidente), `_ler_fallback_persistido`
  é consultado antes de desistir. Zero mudança no caminho feliz (coleta
  funcionando) nem quando o fallback em memória já resolve - o Supabase só
  é consultado como último recurso. `_coletado_em` sempre vem da coleta
  real original, nunca "agora".
- **Pendência explícita pro Rodrigo**: rodar `sql/indicadores_fallback.sql`
  no SQL Editor do Supabase de produção (mesmo passo manual de toda tabela
  nova deste projeto).
- **Validação real** (Fase 2, rede real disponível nesta sessão - YFinance
  respondeu normalmente, não reproduz o bloqueio de IP de datacenter do
  Streamlit Cloud): `analise_ticker`/`render_equity_research_executivo`
  testados de ponta a ponta com WEGE3 e PETR4 reais. Achado um bug real
  nessa validação: a seção "Research das casas" confundia
  `cobertura_research["cobertura"] is None` (banco de research
  indisponível) com `== []` (banco respondeu, nenhuma casa publicou) -
  corrigido, com teste de regressão.
- Testes: `tests/test_prices_indicadores_fallback_persistido.py` (7 casos),
  +1 regressão e +1 teste de cache em `tests/test_analises_equity_research_ui.py`.
  1447 testes passando no total.

## 2026-10-23 (3) — MARKET RESEARCHER: memória operacional persistente

Continuação incremental do PR #148 (correção de escopo). Entrega o
item "memória operacional persistente" pedido - registra achados,
ocorrências e resolução automática, reaproveitando o padrão de upsert
já usado em `data/coletores_status.py` (nunca um log append-only
crescendo sem limite por checagem repetida):

- `sql/market_researcher_achados.sql` (nova tabela, idempotente, RLS
  sem policies - mesmo padrão de todas as outras): upsert por chave
  determinística (coletor|categoria|tipo).
- `data/market_researcher.py`: `registrar_achados_atuais()` (upsert +
  fecha o ciclo automaticamente quando um achado deixa de aparecer -
  marca RESOLVIDO), `historico_achado()`, `listar_achados_historico()`.
- `ui/saude_dados_tab.py`: grava a memória operacional SÓ no clique
  explícito em "ATUALIZAR" (nunca a cada renderização de página) e
  mostra "Nx desde DD/MM" em cada achado que já tem histórico - sem
  painel novo, mesma seção "ACHADOS PRIORIZADOS" já existente.
- Testes: `tests/test_market_researcher.py` (+5 casos: upsert sem
  duplicar, fechamento automático de ciclo, degradação sem banco),
  `tests/test_saude_dados_tab_ui.py` (+4 casos).
- **Pendência explícita pro Rodrigo**: rodar `sql/market_researcher_achados.sql`
  no SQL Editor do Supabase de produção antes da memória operacional
  persistir de verdade (mesmo passo manual que toda tabela nova deste
  projeto já exige).

## 2026-10-23 (2) — MARKET RESEARCHER: correção de escopo, achados priorizados e cobertura cruzada

Correção de escopo do "Market Researcher": a integração anterior
(`data/research/tese.py`, PR #134) é uma funcionalidade real e válida
(tese própria do usuário) mas não é a camada de qualidade/"comitê de
investimentos" que o conceito realmente pedia - não foi removida
(trabalho válido, continua em uso), e a peça que faltava foi entregue à
parte, **sem nenhuma aba nova**:

- `data/market_researcher.py`: fachada sobre o que já existia -
  `achados_qualidade_coletores()` prioriza por impacto o MESMO painel de
  `data/saude_dados.py` (já distinguia fonte indisponível de coleta
  com sucesso sem novidade, essa parte já era madura); `cobertura_cruzada_casas(ticker)`
  cruza `data/research/store.py` por ticker e mostra fato puro - quem
  cobriu, quem não cobriu, e divergência de recomendação só quando o
  campo estruturado real existir em ≥2 casas (nunca por título/
  sentimento de matéria).
- Surfaced em **SAÚDE DOS DADOS** (seção "MARKET RESEARCHER — ACHADOS
  PRIORIZADOS") e **RESEARCH › Casas de Análise** (seção "COBERTURA
  CRUZADA — WATCHLIST") - páginas que já existiam.
- Zero coletor novo, zero tabela nova, zero chamada de IA nova. Testes:
  `tests/test_market_researcher.py`, `tests/test_saude_dados_tab_ui.py`,
  cobertura nova em `tests/test_research_casas_analise_ui.py`.
- Doc atualizado: `docs/market-researcher-integracao.md` (seção 12).
- Confirmado que o app sobe sem `ImportError` na `main` atual (auditoria
  explícita pedida - nenhum erro de import encontrado nela).

## 2026-10-23 — MARKET MAKERS integrado ao RADAR e ao Morning Call + causa raiz dos e-mails corrigida

Causa raiz real encontrada e corrigida pros dois e-mails que apareciam
como falha em produção (alerta WEGE3 "E-MAIL: FALHOU" no RADAR; edição
de 22/10 "FALHA_ENVIO" no Morning Call) - **os dois compartilham o
mesmo `jobs/email_utils.py` e o mesmo workflow**, então era a mesma
causa pros dois:

- `.github/workflows/radar-morning-call.yml` resolvia `EMAIL_PROVIDER`
  pra `'resend'` sempre que o secret não estivesse configurado (nunca
  esteve) - **mesmo com `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD` já
  configurados** (Google Workspace) e `EMAIL_FROM` apontando pra um
  domínio `@gmail.com` que o Resend nunca verifica (não é domínio do
  Pregão) - resultado: todo envio por e-mail do projeto falhava com
  HTTP 403 "domain not verified". O fallback agora é `'smtp'`, igual ao
  default do próprio código (`jobs/email_utils.py:enviar_email`) -
  nenhum secret precisou mudar, só o workflow parou de ignorar o que já
  estava configurado. Teste de regressão:
  `tests/test_workflow_radar_morning_call.py`.
- `jobs/email_utils.py`: STARTTLS do SMTP agora valida o certificado do
  servidor (`ssl.create_default_context()`) - sem isso, `smtp.starttls()`
  usava um contexto sem `CERT_REQUIRED`/checagem de hostname, TLS
  criptografado mas vulnerável a MITM.

**MARKET MAKERS** (`data/market_makers.py`): primeira página dedicada à
inteligência de mercado que o RADAR já calculava espalhada em "Minha
Tese"/copiloto (`data/radar.py:evidencias_recentes/mudancas_tese/
catalisadores`) - nenhum coletor novo, nenhuma chamada de IA nova, só
uma fachada reaproveitada pelos três:

- RADAR › Alertas: cada alerta de queda agora mostra, quando há
  evidência real (mudança de tese/CVM ou catalisador na mesma janela),
  o contexto do movimento com fonte/data - nunca inventa um motivo
  quando não há evidência rastreável.
- Morning Call (`data/morning_call_editorial.py:montar_edicao`): nova
  seção "MARKET MAKERS — CATALISADORES E RISCOS" com o contexto dos
  ativos que a própria edição já está citando no dia (detecção por
  ticker/nome de empresa no título, `tickers_mencionados`).
- Área própria `ui/market_makers_tab.py` (navegação): visão agregada da
  watchlist (mudanças de tese, catalisadores dos próximos 60 dias,
  riscos de qualidade dos indicadores), pra RADAR e Morning Call nunca
  precisarem repetir a consulta nem o usuário precisar ir atrás da
  evidência em telas separadas.
- Testes: `tests/test_market_makers.py`, `tests/test_market_makers_tab_ui.py`,
  cobertura nova em `tests/test_radar_tab_fontes_ui.py` e
  `tests/test_morning_call_editorial.py`.

## 2026-10-22 — Cadastro de posições reais (quantidade + preço médio) e Risco da Carteira de verdade

RADAR › Acompanhamento mostrava, de propósito, um aviso honesto dizendo
que sem posição real cadastrada não dava pra calcular concentração,
correlação, volatilidade, drawdown ou cenário de estresse - só a
watchlist (lista de tickers, sem quantidade/peso) existia. Essa feature
implementa o cadastro que faltava e troca o aviso pelo cálculo real
quando há posição, preservando o aviso (agora mais específico: banco
indisponível vs. ninguém cadastrou ainda vs. nenhuma cotação disponível)
pra quem não cadastrou nada.

- **Tabela nova** `posicoes_carteira` (`sql/posicoes.sql`, idempotente,
  nunca apaga dado - mesmo padrão de `sql/ia_cache.sql`): 1 linha por
  (sub, ticker) com quantidade/preço médio/data de referência.
- **Camada de dados** `data/posicoes.py`: `obter_posicoes`/`salvar_posicao`
  (upsert - cadastrar de novo o mesmo ticker atualiza, nunca duplica)/
  `remover_posicao`, com a mesma distinção de sempre entre `None` (banco
  indisponível) e `[]` (ninguém cadastrou nada). Testado com Supabase
  mockado (`tests/test_posicoes.py`).
- **`data/radar.py:risco_carteira`** agora calcula, só com os ativos que
  têm posição cadastrada: concentração por ativo e por setor
  (`config.IBOVESPA_SETORES`), correlação entre os ativos (retornos
  diários, janela de 6 meses), volatilidade anualizada e drawdown máximo
  da carteira ponderada pelo valor atual de cada posição, e um cenário de
  estresse (impacto estimado se o Ibovespa cair, ponderado pelo beta real
  de cada ativo). Ativo sem cotação ou sem histórico suficiente nunca
  entra no cálculo com valor inventado - só é listado como ausente.
- **UI** (RADAR › Acompanhamento e RADAR composto): formulário de
  cadastro/remoção de posições dentro do próprio expander "Risco da
  carteira" (nenhuma área nova na navegação) + tabelas de
  concentração/correlação/cenário de estresse.
- Testes: `tests/test_radar.py` (casos honestos + cálculo real
  mockando cotação/histórico/beta), `tests/test_posicoes.py`. Suite
  completa (1210 testes) roda limpa.

## 2026-10-19 — Fotos das notícias: validação com rede REAL encontra causa raiz nova (`selectolax`) + bug de avatar no JSON-LD

Retoma a PR #83 (imagem desacoplada do resumo de IA - ver entrada abaixo),
que não teve acesso de rede pra validar contra fontes reais. Esta rodada
teve (confirmado: `news.google.com`, UOL, InfoMoney etc. respondendo 200).

- **Causa raiz NOVA, mais fundamental que a da PR #83**: `requirements.txt`
  nunca fixava `selectolax` (dependência transitiva do
  `googlenewsdecoder`) - uma instalação nova pega a `1.0.0+`, que removeu
  o backend que o decoder usa, e `gnewsdecoder` fica `None` (mesmo
  `ImportError` do hotfix `9f26234`, que só evitou o crash no startup,
  nunca restaurou a função). Sem decoder, `_resolver_link_real` NUNCA
  resolve nenhum link `news.google.com/rss/articles/...` - a origem de
  praticamente toda matéria do app (busca por ticker, TOP MERCADO Brasil,
  feed NOTÍCIAS) - então nem o texto nem a foto são extraídos pra essas
  matérias, resumo de IA incluso. Confirmado real: amostra de 25 matérias
  do TOP MERCADO foi 24/25 "não foi possível resolver o link original do
  Google News" com `selectolax` sem pin; 0/25 depois de fixar
  `selectolax<1.0`. **Fixado em `requirements.txt`.**
- **Bug real de correspondência (JSON-LD)**: matéria assinada "Reuters" no
  InfoMoney devolvia como foto o avatar do autor (`reuters.png`, selo
  genérico de qualquer matéria da agência) em vez da foto da matéria - o
  node `{"@type": "Person", "image": {...}}` é um item solto do array
  `@graph` (padrão Yoast SEO), não alcançado via a chave `author` (que já
  era excluída) - batia direto na chave `"image"` genérica, igual um
  `NewsArticle` de verdade bateria. `data/news.py:_urls_imagem_jsonld`
  passa a excluir qualquer node `Person`/`Organization` como fonte de
  imagem, independente de como foi alcançado.
- **Amostra real validada** (TOP MERCADO Brasil+Internacional, depois dos
  2 fixes acima): 32 fotos confirmadas por rede (inspecionadas manualmente
  título × imagem, nenhuma incorreta encontrada), 5 bloqueios reais
  (401/403 contra Reuters.com/FT.com/paywall - confirmado fora do
  pipeline, não é bug), 3 sem imagem útil de verdade.
- **2 limitações reais, documentadas e NÃO corrigidas** (risco de piorar
  o que já foi corrigido antes, sem evidência suficiente do ganho):
  Getty Images/istockphoto são rejeitados mesmo quando é a foto editorial
  real (Hollywood Reporter, caso real confirmado); dedup de imagem
  repetida só funciona dentro do mesmo lote de coleta, um publisher de
  cauda longa pode reusar a mesma imagem-padrão em tickers diferentes
  processados em execuções separadas do coletor (caso real confirmado:
  `acionista.com.br`).

Arquivos: `requirements.txt`, `data/news.py`,
`tests/test_news_imagens_pipeline.py` (+1 caso), `PROGRESSO.md`. Suíte:
1031 passed.

## 2026-10-19 — PREGÃO 2.0: navegação em 7 áreas + MAIS, com subabas e rotas na URL

Reorganização da navegação (matriz completa em `docs/arquitetura-pregao-2.md`).
Nada foi removido: cada aba antiga virou subaba de uma área.

- **Áreas:** MERCADO (Visão Geral, Painel, Agenda, Mercados Globais) ·
  NOTÍCIAS (Destaques, Brasil, Internacional, Empresas, Documentos CVM) ·
  RADAR (Alertas, Carteiras Recomendadas, Oportunidades, Acompanhamento) ·
  ANÁLISES (Empresas, Fundamentos, Valuation, Teses) · MACRO (Indicadores,
  Juros, Câmbio e Commodities, Calendário Econômico) · SETORES (Mapa
  Setorial, Visão por Setor, Catalisadores) · MORNING CALL (Edição Atual,
  Relatório Completo, Histórico, Preferências) · MAIS (Watchlist,
  Configurações; Sistema e Saúde dos Dados só para admin).
- **Rotas na URL** (`?aba=radar&sub=alertas`): link direto, recarregar e
  voltar/avançar do navegador funcionam; rota inválida ou oculta cai na
  padrão com aviso. Cada área lembra a última subaba aberta.
- **Workspaces preservados** (Visão Geral, Painel, Indicadores): mesmas
  chaves de layout, nenhuma configuração do usuário perdida.
- **Vínculos:** notícia → empresa/setor (só tickers citados e setores já
  classificados na coleta), empresa → notícias/radar/fundamentos/valuation/
  setor, setor → empresas/notícias, juros → setores (texto editorial do
  catálogo), atalhos da Visão Geral.
- **Morning Call no app:** edição publicada, histórico (sem expor
  destinatários), prévia e PDF sob demanda — nunca envia e-mail.
- **Pendências declaradas na própria tela:** agenda de divulgações
  econômicas, teses/itens salvos persistentes, séries históricas de
  fundamentos, valuation por cenários.

## 2026-10-19 — Fotos das notícias: imagem desacoplada do resumo de IA, validação com estado e reavaliação

**Causa raiz** (rastreada no código atual, ponta a ponta): a foto de um card
só era persistida DENTRO do resultado de um resumo de IA bem-sucedido
(`ia_cache.obter_resumo_com_cache` só grava resumo real). O coletor de
produção roda sem `GROQ_API_KEY` (achado do run 39088619143) e
`pregerar_resumos_news` para antes de baixar qualquer matéria; com cota
esgotada, paywall/JS sem texto ou resumo reprovado, a og:image já achada
era descartada junto. Resultado: quase nenhum card ganhava foto, e TOP
MERCADO/VISÃO GERAL nem tinham miniatura.

Correções:

1. **Registro próprio de imagem** na mesma tabela `resumos_ia_cache` (sem
   schema novo): chave derivada da chave do resumo, `origem='news_imagem'`,
   upsert idempotente (`ia_cache.salvar_registro_imagem`). Lido na mesma
   leitura em lote do feed (`obter_resumos_prontos`, agora em lotes de 100
   chaves).
2. **`pregerar_imagens_news`** (chamado pelo `coletor_local.py`, sem IA,
   roda mesmo sem Groq): baixa a página da matéria (manchete do card
   primeiro), aplica os filtros de genérica e verifica por rede.
3. **Verificação com estado** (`_verificar_imagem_url`): distingue falha
   temporária (timeout, conexão, 429, 5xx) de permanente (404/410, não
   imagem, SVG, pixel, redirecionamento pra placeholder). Timeout na
   validação não apaga mais a foto pra sempre.
4. **Política de reavaliação**: confirmada nunca; erro temporário em 2h;
   não-verificada em 6h; ausente/inválida em 24h; repetida em 72h; no
   máximo 4 tentativas por grupo.
5. **Associação**: a mesma URL de foto em matérias de assunto diferente
   (og:image reciclada, ex. UOL "fechamento") é descartada; a própria URL
   da matéria nunca vira foto (o fallback do trafilatura escapava desse
   filtro — bug real pego pelo teste); SVG/ICO e arquivos de
   compartilhamento fixos (`og-image.png`, `share.jpg`...) recusados. Os
   filtros atuais são reaplicados NA LEITURA: foto de banco de imagens
   cacheada antes do PR #60 some sem backfill.
6. **UI**: capa do modal recortada 16:9 dentro do `.news-capa` (antes
   `st.image` solto mostrava retrato em altura total); segunda via com
   fallback em vez de `st.image(url)` quebrado; no celular a capa COM foto
   era espremida em 64px (seletor `:has(.news-capa-fallback)` casava com o
   fallback oculto); imagem que falhava antes do listener instalar ficava
   quebrada (varredura adicionada); miniatura 30px em TOP MERCADO, VISÃO
   GERAL e no bloco de notícias da EQUITY (oculta no celular, onde as
   colunas wire empilham); modal usa o registro de imagem quando o resumo
   não trouxe foto.

Ajustes da validação de integração (mesmo dia): listas wire (TOP
MERCADO, VISÃO GERAL, EQUITY) leem as miniaturas com cache de 2 min, em
vez de ir ao Supabase a cada rerun; lote com falha em `obter_varios` passa
a ir pro log; testes do coletor deixam de executar a etapa real de
imagens (+3 testes do coletor: roda sem Groq, não roda sem persistência,
exceção não muda o exit code).

Revisão de correspondência notícia ↔ foto (2ª rodada, mesmo dia),
todos os bugs reproduzidos em teste antes da correção:
- foto reciclada no formato diário recorrente ("Ibovespa fecha em alta
  hoje" x "... em queda hoje", dias diferentes) passava como o mesmo fato
  (sobreposição de títulos 0,75); agora o mesmo fato também exige ≤12h
  entre as publicações e direção de mercado compatível;
- link que redireciona pra home/login/assinatura/consentimento não vira
  foto (a og:image dessas páginas é a capa padrão do site);
- JSON-LD: imagem de matéria relacionada (`hasPart`, `relatedLink`,
  `mentions`, `itemListElement`...) ignorada; `ImageObject.url` dentro de
  `image` passa a ser aceito (formato schema.org mais comum, ignorado antes);
- 401/403 na validação = bloqueio (temporário), não imagem inexistente;
- URL assinada/expirável nunca fica "confirmada" (reavaliada em 6h);
- `validar_amostra_real.py`: amostra real reprodutível, somente leitura.

- `validar_amostra_real.py` passa a ser somente leitura de fato: a coleta
  do TOP MERCADO chamava `registrar_tentativa` (grava em
  `coletores_status`) e o script desliga Supabase/registro/IA antes de
  coletar; a classificação automática nunca marca "correto" (bloqueio,
  timeout, 401/403 = `bloqueado`) e `--apurar` calcula a taxa só sobre
  correto + incorreto.

Testes: `tests/test_news_imagens_pipeline.py` (54 casos, tudo mockado).
Suíte: 966 passed (Python 3.13 e 3.12). Validação visual em harness local
(`docs/evidencias/imagens-news-20261019/`) — dados sintéticos; sem acesso
a sites reais nem ao Supabase neste ambiente.

## 2026-10-18 (3ª passada) — 2 bugs reais encontrados pela VALIDAÇÃO VISUAL do backfill anterior

O backfill autorizado das 6 linhas (PR #60) escreveu, numa primeira
tentativa, 3 imagens erradas - só descobertas porque cada imagem nova
foi baixada e **inspecionada visualmente de verdade** antes de declarar
sucesso (nunca só "a função não lançou exceção"). As 3 foram corrigidas
pra `None` na hora (mesmo escopo já autorizado). Rastreando a causa
raiz de cada uma, 2 bugs reais e distintos em
`data/news.py:_extrair_texto_artigo`/`_imagem_parece_generica`:

1. **`_imagem_parece_generica` só checava o CAMINHO da URL, nunca o
   HOST**: um ícone de símbolo de Bitcoin (SVG 18x18) hospedado em
   `s3-symbol-logo.tradingview.com/crypto/XTVCBTC.svg` passou pelo
   filtro porque `"logo"` estava no hostname, não no caminho. Agora
   host e caminho entram na mesma checagem.
2. **O fallback de imagem lazy-loaded ESCALAVA pro seletor "main" (um
   escopo bem mais amplo - cabeçalho, selo de categoria, branding)
   mesmo quando a página TINHA um `<article>` de verdade mas nenhuma
   foto válida dentro dele** - reintroduzindo exatamente o risco de
   pegar imagem de fora do conteúdo da matéria que a exclusão de
   `<article>` aninhado/widget existe pra evitar. Caso real: o
   `<article>` do InfoMoney não tem foto própria (correto, resultado
   deveria ser `None`), mas o fallback pra `"main"` pegou o logo do
   produto "IM Trader" no cabeçalho da página, ANTES do `<article>`
   começar. Corrigido: só tenta o próximo seletor quando o ATUAL não
   bate em NENHUM bloco - nunca como escalada após uma busca legítima e
   vazia dentro do `<article>`.

Também adicionada, nesta mesma investigação, uma exclusão por CLASSE
pro fallback de imagem lazy-loaded: qualquer ancestral com classe
batendo um marcador de widget (`cta`, `anuncio`, `ads`, `publicidade`,
`newsletter`, `promo`, `banner`, `cadastro`, `inscricao`,
`advertisement`, `patrocinado`, `sponsor`, `lead-magnet`) é ignorado -
achado real: o InfoMoney embute um lead-magnet/newsletter como
`<div class="im-cta">...<img>...</div>` DENTRO do `<article>`, sem
nenhum `<article>` aninhado (a exclusão antiga não cobria esse caso).

**Resultado confirmado contra os casos reais**: TradingView/Cointelegraph
(2 linhas do backfill) agora resolve pra uma imagem REAL e específica
da matéria (gráfico de candles BTC/USD do próprio TradingView,
inspecionado visualmente - valores batem com o texto da matéria).
InfoMoney continua `None` (nenhuma foto real existe na página - 3
candidatas diferentes tentadas ao longo desta investigação, todas
genéricas/branding, nenhuma a foto da matéria - `None` é o resultado
correto, não uma falha de extração).

**`data/news.py`** — `_imagem_parece_generica` (host + caminho, não só
caminho), fallback de imagem lazy-loaded (exclusão por classe de
widget, correção do bug de escalada de escopo).

Testes novos: `tests/test_news_qualidade_editorial.py` (+4 casos) -
logo no hostname rejeitado, imagem dentro de widget CTA ignorada,
`<article>` sem foto nunca escala pro escopo mais amplo.

803/803 testes passando, `compileall` limpo.

## 2026-10-18 — fix: imagens ilustrativas erradas nos cards de NEWS (3 causas reais, não geração por IA)

Bug reportado pelo Rodrigo: card da Vale (VALE3, minério de ferro,
expansão de cobre) mostrando uma imagem que não é a foto da matéria.
Confirmado primeiro que **não existe geração de imagem por IA em
nenhum lugar do projeto** (buscado o codebase inteiro por qualquer
integração de geração de imagem - nenhuma encontrada). Rastreando o
cache de produção (`resumos_ia_cache`) e reprocessando os casos reais
com o pipeline atual, encontradas 3 causas reais e distintas - todas em
`data/news.py:_extrair_texto_artigo`, nenhuma delas geração sintética,
todas "imagem real hospedada pelo veículo, mas não é a foto da
matéria":

1. **Foto de banco de imagens re-hospedada**: `spacemoney.com.br`
   publica uma foto do Pexels (`thumbnailUrl` do JSON-LD) no próprio
   domínio como se fosse a capa - passava em todos os filtros
   anteriores (URL válida, não bate padrão de logo/favicon). Fix:
   `_PADROES_IMAGEM_GENERICA` ganhou os nomes de banco de imagens mais
   comuns (pexels, unsplash, shutterstock, istockphoto, gettyimages,
   depositphotos, 123rf, vecteezy, pixabay, dreamstime, adobestock,
   freepik) - o nome do arquivo preserva o padrão do banco de origem
   mesmo após o re-upload.
2. **Chave "url" do JSON-LD tratada como imagem**: o node `WebPage` do
   `@graph` (padrão Yoast SEO, usado por vários publishers BR) tem uma
   chave `"url"` genérica apontando pro link da PRÓPRIA página -
   `_urls_imagem_jsonld` tratava isso como candidata a imagem,
   fazendo `imagem` virar a MESMA URL do artigo (nunca uma imagem de
   verdade). Removida "url" da lista de chaves candidatas -
   `contentUrl`/`primaryImageOfPage`/`image`/`thumbnailUrl` continuam
   (são específicas de imagem, sem essa ambiguidade).
3. **Logo da organização tratado como imagem**: o node `Organization`
   do mesmo `@graph` tem um `"logo"` inline (ImageObject com
   `contentUrl` de verdade) com a MARCA do veículo - a varredura
   catch-all recursava pra dentro e aceitava o logo do site como foto
   da matéria. `"logo"`/`"publisher"`/`"author"` agora nunca são
   percorridas nessa varredura (são sempre identidade de marca/pessoa,
   nunca o conteúdo visual da própria matéria).

Durante a investigação, o fallback de imagem lazy-loaded adicionado
ontem (ver entrada "2ª passada" abaixo) também mostrou uma lacuna: sem
checar a dimensão declarada da própria `<img>`, um avatar de autor
40x40 era aceito antes de qualquer foto de capa real dentro do bloco
principal. Corrigido com o mesmo limiar já usado pro `og:image:width`
(`_LARGURA_MINIMA_IMAGEM_EDITORIAL`), lendo o atributo `width` da
própria tag.

**`data/news.py`** — `_PADROES_IMAGEM_GENERICA` (+ bancos de imagens,
+ "default"/"avatar", + "news-story"/"illustrations/" do TradingView -
achado da auditoria integral, ver abaixo), `_urls_imagem_jsonld` (remove
"url", exclui "logo"/"publisher"/"author" da varredura catch-all),
fallback de imagem lazy-loaded (guarda de dimensão via atributo `width`
da tag).

Testes novos: `tests/test_news_qualidade_editorial.py` (+7 casos) -
banco de imagens rejeitado por nome (isolado e ponta a ponta),
placeholder do TradingView rejeitado, "url" do WebPage nunca vira
imagem, logo da Organization nunca vira imagem, avatar pequeno é
pulado em favor da foto real seguinte.

Confirmado ponta a ponta contra o artigo real do spacemoney.com.br que
originou o relato (Vale Base Metals/Exiro Nickel/Thompson): antes dos
3 fixes, `imagem` passava por pexels → URL da própria página → logo do
site, nessa ordem, conforme cada bloqueio anterior era corrigido;
depois dos 3, `imagem` corretamente vira `None` (este artigo
específico não tem foto editorial própria - nenhuma das 3 imagens
"reais" encontradas era a foto da matéria).

**Auditoria INTEGRAL do cache de produção** (read-only, nenhuma escrita
- script descartável, credenciais nunca expostas): das 60 linhas
`origem=news`/`status=concluido` com imagem persistida, reprocessadas
TODAS com o pipeline corrigido e comparadas 1 a 1 com o valor atual:

- **52 iguais** (84,7% das 60) - imagem já era a correta, sem mudança.
- **8 divergentes** - valor mudou ao reprocessar com os 3 fixes:
  - **3 linhas** = as 3 reincidências do MESMO artigo da Vale
    (spacemoney.com.br/Thompson, cacheado 3x por chegar via links
    diferentes do Google News) - pexels → `None`. Confirma e fecha o
    relato original.
  - **1 linha** = `s.tradingview.com/.../illustrations/news-story.jpg`
    (br.tradingview.com, matéria da Cointelegraph) - mesmo achado
    confirmado por 2 linhas distintas com URL idêntica pra conteúdo
    diferente (placeholder genérico do TradingView). Fix novo nesta
    mesma passada: `"news-story"`/`"illustrations/"` adicionados a
    `_PADROES_IMAGEM_GENERICA`.
  - **1 linha** = `br.advfn.com` com imagem de `investidor10.com.br`
    (domínio diferente do artigo) → `None` após o fix (causa exata não
    isolada - resultado ficou mais conservador, não pior).
  - **3 linhas** (2 chaves de cache, mesmo artigo real de
    `economia.uol.com.br` sobre fechamento de dólar/bolsa, reprocessado
    2x em momentos diferentes) = resultado **inconsistente**: imagens de
    `jornaldebrasilia.com.br`/`static.poder360.com.br` (cache antigo,
    cross-domain) viraram, numa passada, a `og:image` real declarada
    pelo próprio UOL (`conteudo.imguol.com.br`, domínio correto) e,
    noutra passada do MESMO artigo, `None`. Investigado: a `og:image`
    que o UOL declara pra esse artigo é datada de 2022
    (`.../2022/01/31/...-1643631825655...`) - um header genérico que o
    UOL reutiliza em todo artigo do formato recorrente "fechamento
    dólar/bolsa hoje", não uma foto específica do dia. **Não é um bug
    de extração** (é literalmente o que o publisher declara como
    og:image) e **não foi corrigido nesta PR** - nenhum sinal
    disponível na página isolada (nome de arquivo, dimensão, domínio)
    diferencia isso de uma foto editorial legítima; só fica visível
    comparando contra OUTRAS matérias no cache (a mesma URL reaparecendo
    em artigos de dias diferentes). Registrado como pendência explícita
    abaixo, não escondido.
- **0 erros** ao reprocessar (todas as 60 linhas buscadas e comparadas
  com sucesso - nenhuma falhou por timeout/rede/parsing).

**Pendência explícita, NÃO corrigida nesta PR**: imagem "real"
(hospedada pelo próprio veículo, og:image declarado de verdade) mas
RECICLADA entre várias matérias diferentes ao longo do tempo (padrão
observado no UOL) exigiria um 4º tipo de verificação - comparar a URL
da imagem contra as de OUTRAS linhas já cacheadas (ex: "essa URL já
apareceu em N matérias com título/fonte diferentes? então é suspeita")
- um mecanismo com estado, consultando o cache inteiro, diferente de
tudo que existe hoje (checagem sempre por página isolada). Fora do
escopo desta correção (achado novo, não o bug relatado), fica como
sugestão de investigação futura caso o Rodrigo queira.

## 2026-10-17 (2ª passada) — correção da causa raiz real do bug de imagens dos cards

Retomando a investigação abaixo (que já deixava em aberto "confirmar
visualmente em produção que um CDN específico de fato libera a imagem"):
validação real contra produção mostrou que a hipótese de User-Agent
bloqueado **não é a causa principal**. Evidência:

1. Testei diretamente 4 CDNs de imagem reais (g1/glbimg, infomoney,
   moneytimes, cnnbrasil) com os 2 UAs de bot antigos e o UA de
   navegador novo - as 3 variantes voltaram 200 OK com Content-Type de
   imagem correto nos 4 casos. Nenhum bloqueio por UA.
2. Consulta read-only ao cache `resumos_ia_cache` em produção (sem
   alterar nada): das últimas 67 linhas `origem=news` concluídas, **54
   (80%) já tinham imagem usando o código ATUAL (sem este fix)** - a
   maioria das fontes nunca foi bloqueada por UA.
3. Rastreei as 8 linhas restantes sem imagem (nunca "parcial") ponta a
   ponta: 100% vinham de só 2 fontes (nenhuma por CDN bloqueando UA):
   - `guiadoinvestidor.com.br`: às vezes a página simplesmente não tem
     foto própria (nenhuma `<img>` antes do bloco de "relacionados");
     quando tem, não declara `og:image`/`twitter:image`/JSON-LD nenhum
     - a foto real só existe via lazy-load (`data-lazy-src`), que
     nenhum dos 3 blocos de extração (meta tags, JSON-LD, itemprop)
     olhava.
   - `euqueroinvestir.com`: Next.js com HTML servido via streaming de
     React Server Components - não existe `<meta og:image>` real nem
     um `<script type="application/ld+json">` de fato no HTML estático
     (o que parece JSON-LD é um blob serializado dentro de outro
     script). **Impedimento externo confirmado** - exigiria executar
     JS (headless browser) pra extrair; fora de escopo deste coletor.

**`data/news.py`** — novo último fallback em `_extrair_texto_artigo`:
quando nenhum og:image/twitter:image/JSON-LD/itemprop/trafilatura
resolve, procura a primeira `<img>` dentro do bloco de artigo principal
(`article`/`main`/`[itemprop="articleBody"]`) que NÃO esteja dentro de
um `<article>` ANINHADO (achado real: a mesma página embute os
"relacionados" como `<article>` aninhado dentro do principal - sem essa
exclusão, uma matéria sem foto própria às vezes "roubaria" a foto de
outra matéria do bloco de relacionados), usando `data-lazy-src`/
`data-src`/`data-original`/`src` nessa ordem. Validado contra as 2
matérias reais do `guiadoinvestidor.com.br` que estavam sem imagem no
cache de produção - as 2 agora extraem a foto correta (confirmado por
HTTP real, imagem carrega e é tematicamente coerente com a matéria).
`euqueroinvestir.com` continua sem imagem (esperado - impedimento
externo, não uma falha deste fallback).

Testes novos: `tests/test_news_qualidade_editorial.py` (+2 casos) -
imagem lazy aceita quando não há sinal melhor, e nunca "rouba" imagem
de `<article>` aninhado.

**Pendência que NÃO foi resolvida nesta passada**: as 8 linhas antigas
no cache de produção (geradas antes deste fix) continuam com
`imagem=None` pra sempre - `resumos_ia_cache` não tem TTL, só expira se
o conjunto de fontes do grupo mudar. Backfill pontual autorizado
separadamente (reprocessar só essas 8 chaves, nunca um bump de versão
genérico que reprocessaria tudo à toa).

## 2026-10-17 — fix: imagens dos cards de NEWS (causa raiz: User-Agent de bot bloqueado pelo CDN)

Bug reportado pelo Rodrigo ("imagens dos cards de notícias não exibem
corretamente"). Rastreado o fluxo completo (coleta → cache Supabase →
backend → frontend, 2 blocos: feed da lista e capa do modal) - os
NOMES de campo ("imagem") e o pipeline de extração (`data/news.py:
_extrair_texto_artigo`) já estavam corretos e preservando a URL sem
troca entre matérias. A causa raiz real identificada foi nas 2
chamadas de REDE relacionadas a imagem, que usavam um User-Agent
auto-identificado como bot (`"PregaoApp/0.1 ..."` na validação em lote,
`"...PregaoNews/1.0)"` no download da capa) - diferente do download do
ARTIGO, que já usa UA de navegador real justamente porque vários hosts
bloqueiam bot conhecido. CDNs de imagem de veículo BR costumam aplicar
esse mesmo bloqueio só na imagem, fazendo `_url_imagem_utilizavel`
(pré-processamento em lote que popula o cache lido pelo feed sem
request por card) descartar `imagem=None` em og:image válidas antes de
chegar no cache.

- **`data/news.py`** — nova constante `_HEADERS_IMAGEM` (UA de
  navegador real, mesmo do download de artigo) usada só por
  `_url_imagem_utilizavel`; `_HEADERS` (RSS do Google News) inalterado.
- **`ui/news_tab.py`** — `_baixar_imagem_capa` (download da capa do
  modal) trocado pro mesmo UA de navegador real. `_thumb_html` (thumb
  do feed, nunca passa pelo proxy por design - zero request por card) e
  `_capa_html` (2ª via da capa) ganharam `referrerpolicy='no-referrer'`
  no `<img>`: hotlink direto do navegador fica exposto a bloqueio por
  Referer, que o proxy server-side da capa nunca enfrenta.
- Testes novos: `tests/test_news_imagem_cards.py` (16 casos) - UA correto
  nas 2 chamadas de rede, `referrerpolicy` nos 2 `<img>`, imagem
  ausente/inválida/pixel-de-rastreio continuam tratadas sem inventar
  URL, mesmo campo `"imagem"` chega idêntico ao thumb e à capa com
  URLs de 2 hosts diferentes, CSS de corte (`object-fit: cover`) e o
  listener global de fallback continuam intactos.
- **Limitação explícita**: sem acesso a browser real neste sandbox -
  confirmado por teste automatizado + inspeção de código que o backend
  agora envia UA de navegador e `referrerpolicy` corretos; falta
  confirmar visualmente em produção que um CDN de veículo específico
  de fato libera a imagem com esses headers (mesma pendência já
  registrada no BACKLOG desde a FASE C, agora com a causa mais provável
  corrigida em vez de só o fallback visual).

## 2026-10-14 — Radar de quedas e Morning Call independentes

- Adicionados `data/radar_quedas.py` e `jobs/radar_quedas.py`: consolidação por ticker/pregão, limiar estrito abaixo de -4%, registro persistente e e-mail separado por evento.
- Adicionado `jobs/morning_call.py`: briefing diário independente, usando cotações, macro e manchetes já existentes; indisponibilidade de fontes é indicada sem inventar números.
- Adicionado `jobs/email_utils.py`: SMTP configurável apenas por variáveis de ambiente.
- Adicionada migration `sql/radar_research.sql`, painel de alertas no RADAR e workflow separado `.github/workflows/radar-morning-call.yml`.
- Limitação: Genial é a única fonte de recomendações estruturadas conectada nesta fase; bloqueios de rede podem impedir atualização. XP/BTG não são considerados fontes confirmadas de carteira.
- Configuração operacional exige migration Supabase e GitHub Actions secrets SMTP/Supabase; execução e entrega reais só ficam comprovadas após rodar o workflow com credenciais válidas.


Entradas curtas por commit, em português simples: o que mudou e por quê.
Mais recente primeiro.

## 2026-10-13 (continuação 2 — SAÚDE DOS DADOS distingue tabela ausente de credencial/conexão)

Sessão autônoma agendada, retomando a sessão anterior (que bateu o
limite de uso de 5h após só 79s, sem editar nada) e terminando o
pedido original do Rodrigo (seção 2): o diagnóstico de infraestrutura
tratava "tabela ausente" e "credencial/conexão inválida" como o MESMO
sinal binário, acendendo sempre o banner VERMELHO mesmo quando o
problema real era credencial (que deveria ser AMARELO). Ver PROGRESSO.md
"CONTINUAÇÃO 2" pro relatório completo, inclusive a ação exata que só o
Rodrigo pode executar em produção.

- **fix: `data/coletores_status.py`** — `tabela_disponivel()` deixa de
  ser `bool | None` e passa a classificar a exceção real (texto +
  `.code`/`.message`/`.details`/`.hint`, mesmo shape de
  `postgrest.exceptions.APIError` confirmado lendo a lib instalada,
  versão `2.32.0`) em 1 de 5 resultados: `True` (ok), `TABELA_AUSENTE`
  (PGRST205/"Could not find the table"), `CREDENCIAL_OU_CONEXAO` (401/
  403/JWT/API key/RLS/timeout/DNS/SSL), `ERRO_DESCONHECIDO` (nenhum dos
  sinais acima) ou `None` (Supabase em si fora do ar/sem credencial
  nenhuma configurada — `obter_cliente()=None`, inalterado).
- **`ui/saude_dados_tab.py`** — banner específico pra cada um dos 3
  novos casos de falha (vermelho só pra `TABELA_AUSENTE`; amarelo pra
  `CREDENCIAL_OU_CONEXAO` com a ação de conferir `supabase.secret_key`
  nos Secrets do Streamlit Cloud; amarelo pra `ERRO_DESCONHECIDO`
  apontando pro log real).
- 6 testes novos/reescritos em `tests/test_coletores_status.py`
  (9/9b/9c/9d/9e/9f, mock do erro real sem rede) cobrindo os 3 estados
  de falha + sucesso com histórico vazio; suite completa (30 arquivos
  de teste) reinstalada com as versões exatas de `requirements.txt`
  (`streamlit==1.64.0`, `supabase==2.31.0`) e **100% passando**;
  `compileall`/`pyflakes` limpos; `streamlit.testing.v1.AppTest` rodado
  manualmente pros 5 cenários reais (`True`/`TABELA_AUSENTE`/
  `CREDENCIAL_OU_CONEXAO`/`ERRO_DESCONHECIDO`/`None`) — cada um renderiza
  o banner certo, sem exceção.
- Reconfirmado com `curl` (não presumido): `pregao.streamlit.app` e
  `supabase.com` continuam inalcançáveis deste sandbox (`pypi.org` 200
  como controle) — a mesma limitação de rede já documentada nas sessões
  anteriores. A validação final em produção (ver seção 5 em
  PROGRESSO.md) continua **estruturalmente impossível** a partir daqui;
  é a única pendência real do Rodrigo.

## 2026-10-13 (continuação — diagnóstico de infraestrutura da SAÚDE DOS DADOS)

Sessão autônoma agendada, continuando a MISSÃO CRÍTICA — COLETORES logo
após a sessão anterior fechar o relatório (mesmo dia). Fato novo que
disparou esta sessão: o Rodrigo reportou, olhando a PRODUÇÃO real
(`pregao.streamlit.app`), que o painel SAÚDE DOS DADOS continuava
mostrando NEWS/MERCADO/MACRO(BCB)/MACRO(ANBIMA)/CVM/Genial Analisa/XP/
CALENDÁRIO como "Nunca executado" mesmo com as instrumentações já
commitadas. Ver PROGRESSO.md "CONTINUAÇÃO — diagnóstico de
infraestrutura (2026-10-13, mesmo dia)" pro relatório completo.

- **diag: SAÚDE DOS DADOS** expõe quando a tabela `coletores_status`
  está ausente/inacessível no Supabase de produção (nova
  `tabela_disponivel()`, banner `st.error`/`st.warning` no topo da aba)
  - mesma classe de bug (migração SQL manual nunca rodada em produção)
  já confirmada e corrigida pra `eventos_resultados` 8 dias antes
  (`4c17876`, PGRST205). `registrar_tentativa`/`obter_status`/
  `obter_todos_status` também passam a logar a exceção real (antes
  100% silenciosa) - visível no log do Streamlit Cloud. `0ffa117`.
- Conectividade real (categoria C) re-testada com `curl` contra as 10
  fontes de sempre: confirmado de novo 0/10 (política de rede deste
  ambiente, `pypi.org` liberado como controle) - mesma limitação, agora
  reconfirmada com evidência fresca desta sessão.
- Pendência que só o Rodrigo resolve: abrir a aba SAÚDE DOS DADOS em
  produção agora e ver qual banner aparece (vermelho = rodar
  `sql/coletores_status.sql`; amarelo = credencial Supabase ausente no
  `st.secrets` do Cloud; nenhum = causa ainda não identificável sem
  acesso direto a produção).

## 2026-10-13 (MISSÃO CRÍTICA — COLETORES, retomada e conclusão)

Sessão autônoma agendada, retomando uma sessão anterior (2026-10-10)
que bateu o limite de uso no meio de escrever o relatório final. Ver
PROGRESSO.md "MISSÃO CRÍTICA — COLETORES (2026-10-10 a 2026-10-13) —
relatório final" pro relatório completo (achados de 4 subagentes em
paralelo, tabela por coletor, testes de conectividade real).

- **fix: MACRO (Focus/Olinda)** - ano malformado no loop de 3 anos
  abortava os outros 2, mesma classe de bug já corrigida na ANBIMA
  (`e04b295`). `20beed3`.
- **fix: NEWS** - AZUL54 continuava com relevância quebrada no feed
  por ticker (caminho de código diferente do já corrigido em
  `246dff1`) - faltava exceção em `config.TICKER_NOME` pra quando o
  yfinance não resolve o ticker. `fe339ee`.
- **feat: SAÚDE DOS DADOS** passa a instrumentar a busca de NEWS por
  ticker/watchlist (`NEWS (watchlist)`, linha separada de `NEWS`) -
  antes um ponto cego podia mostrar "Coleta OK" com a aba NOTÍCIAS
  vazia. `ee39fd2`.
- **fix: CVM** - cache "preso" no FCA e no IPE (mesma classe de bug já
  corrigida em MERCADO/B3, `9d765e9`) + FCA sem instrumentação de
  saúde (linha nova `CVM (FCA)`). `testar_conexao()` ajustado pra não
  ser mascarado pelo novo fallback. `5987a4a`.
- Suite completa (`384/384`) confirmada explicitamente sob Python
  3.11.17 (a versão real de produção/dev, não 3.12) - inclui o teste
  de regressão do `SyntaxError` que já tinha derrubado produção por
  ~11h antes desta missão (`8fad990`, sessão anterior).
- Conectividade real (categoria C do pedido original) testada com
  `curl` contra as 10 fontes obrigatórias: todas bloqueadas pela
  política de rede deste ambiente cloud (confirmado no log do proxy,
  não presumido) - 0 de 10 comprováveis nesta sessão.

## 2026-10-09 (sessão de verificação/estabilização pós-RADAR)

Sessão autônoma agendada (16h UTC, ~1h40 depois de outra sessão ter
concluído e commitado o RADAR) com mandato amplo (auditoria de
coletores, SAÚDE DOS DADOS, RADAR, editorial NEWS, BR/US, performance,
testes). Ver PROGRESSO.md "FASE VERIFICAÇÃO 2026-10-09" pra relatório
completo (estado confirmado vs. trabalho novo desta sessão).

- **fix: teste de sincronia do resumo live (`tests/test_research_resumo_
  live_sync.py`) falhava sob `pytest tests/` completo** (ordem de
  coleta/import não-determinística fazia `_abrir_resumo_live` ficar com
  o `st.dialog` real em vez do identity-decorator do teste) -
  `importlib.reload` depois do patch resolve independente de ordem.
  `343/343` testes passam agora sob `pytest tests/` completo (antes:
  340/343 - achado e documentado no BACKLOG como pendência, não
  corrigido até esta sessão).
- Sem outras mudanças de código nesta sessão - o restante do mandato
  (coletores, RADAR, editorial, BR/US, performance) foi auditado e
  confirmado já implementado/documentado por sessões anteriores
  (commits até `b8c0a42`), sem bug novo encontrado com evidência real
  dentro das limitações deste sandbox (rede bloqueada pra Supabase/
  yfinance/BCB/Google News/`pregao.streamlit.app`, mesma restrição já
  registrada por sessões anteriores).

## 2026-10-09 (RADAR — nova aba de inteligência de investimentos)

Sessão autônoma agendada, pedido explícito do Rodrigo (RADAR DE
INTELIGÊNCIA DE INVESTIMENTOS). Ver PROGRESSO.md pra arquitetura
completa, matriz fonte-por-módulo e o que foi/não foi validado.

- **feat: nova aba RADAR** (registrada logo após VISÃO GERAL), página
  central com 5 módulos + copiloto - responde "o que mudou?",
  "onde vale investigar?", "o que pode dar errado?":
  - **Mudanças de tese** (prioridade máxima): mudanças reais de
    recomendação/preço-alvo (Genial, via histórico já persistido) +
    fato relevante da CVM, dentro de uma janela (HOJE/7 DIAS/30 DIAS).
    Cada alerta cita fonte clicável, data do evento, e classifica o
    dado como FATO/CÁLCULO INTERNO/DADO INSUFICIENTE - nunca inventa
    argumento contrário sem base real.
  - **Valuation Radar**: tabela com preço/P-L/P-VP/DY/ROE/margem/
    dívida-EBITDA por ativo da watchlist (dado já cacheado, zero
    consulta nova no primeiro load) + comparativo de mediana setorial
    sob demanda (dentro de um `@st.dialog`, só roda quando pedido) -
    sem valor justo/cenário inventado (sem estimativa de analista
    disponível no projeto pra sustentar isso).
  - **Catalisadores**: reaproveita o snapshot do CALENDÁRIO + proventos
    (CVM) já coletados, sem fonte nova nem evento artificial.
  - **Risco da carteira**: estado honesto - o projeto não tem cadastro
    de posições (quantidade/preço médio) hoje, só watchlist; nunca
    trata a watchlist como se fosse a carteira.
  - **Research com evidências**: feed compacto (notícia + documento
    CVM) que abre os MESMOS dialogs editoriais de NEWS/CVM (wrappers
    públicos novos `abrir_card_noticia`/`abrir_card_documento`) - zero
    UI duplicada.
  - **Copiloto de research**: as 4 perguntas sugeridas respondidas de
    forma DETERMINÍSTICA a partir da evidência já agregada acima (sem
    chamada de IA nova) - cita fonte/data real ou declara "dado
    insuficiente" explicitamente, nunca uma síntese inventada.
- `data/radar.py` (camada de agregação) + `ui/radar_tab.py` (UI) +
  17 funções de teste novas (`tests/test_radar.py`).
- Validado: `compileall`/`pyflakes` limpos no repo inteiro, suite
  completa (343 testes, execução direta), harness `AppTest` real (zero
  exceção, clique no copiloto funcionando) e inspeção visual real
  (Playwright/Chromium local, 390/768/1280px, markup real extraído do
  AppTest) - tabela larga usa o mesmo mecanismo de scroll horizontal já
  validado em CVM/PREÇOS (`overflow-x:auto`), confirmado com
  `scrollWidth > clientWidth` + screenshot rolado, não um corte.

## 2026-10-09 (FASE 8 — auditoria funcional, performance e usabilidade)

Sessão autônoma agendada (pedido explícito do Rodrigo). Ver PROGRESSO.md
pra auditoria completa (medições de performance, harness Playwright de
layout, investigação por item do pedido) - resumo dos 2 bugs reais
corrigidos:

- **fix (Morning Call/Lives - "Resumo ainda não gerado" não
  sincronizava)**: `ui/research_tab.py:_abrir_resumo_live` gerava e
  persistia o resumo com sucesso (Supabase, upsert por link - já
  funcionava certo), mas nunca atualizava o dict `rel` em memória (MESMA
  referência que o card da lista usa, `ui/news_tab.py:_cartao_live`) -
  o card continuava mostrando "Resumo ainda não gerado" no MESMO clique
  que acabou de gerar o resumo, só corrigindo no próximo rerun completo
  da página. Corrigido com `rel["resumo"] = resumo` após geração
  bem-sucedida - nunca fabrica/mascara erro, só sincroniza com o que já
  foi persistido de verdade. 3 testes novos (`tests/test_research_
  resumo_live_sync.py`).
- **fix (CALENDÁRIO - coletor de eventos estagnava nos mesmos tickers
  pra sempre)**: `coletor_local.py` sempre passava `config.IBOVESPA_
  SETORES.keys()` na MESMA ordem fixa pro coletor de datas de resultado
  (RI→NEWS→PRAZO_CVM, orçamento de 5min) - como a maioria dos tickers
  nunca chega a CONFIRMADO (RI só lê a URL exata da CVM, taxa de sucesso
  baixa por design) e só CONFIRMADO tem atalho pra pular a rede (fix da
  FASE 6), os tickers do FIM da lista nunca eram tentados, em NENHUMA
  execução, pra sempre. Corrigido com `_universo_rotativo()`: rotaciona
  o ponto de partida da lista a cada janela de 30min (mesmo intervalo do
  agendamento), só usando o relógio - sem tabela/estado novo. 4 testes
  novos (`tests/test_coletor_local.py`).
- **Investigado, sem bug de código confirmado**: "Genial Analisa: nunca"
  (bloqueio de rede já documentado, reconfirmado - não é código);
  "mapa do mercado vazio" e "tabelas/gráficos cortados" em MERCADO (não
  reproduzido com evidência real - testado com harness Playwright real
  contra CSS/layout fiéis ao projeto, sem corte encontrado nos cenários
  testados); candidato de performance (`@st.fragment` em MERCADO/MACRO/
  VISÃO GERAL) identificado e DELIBERADAMENTE não aplicado por risco
  documentado no sistema de drag/resize (`ui/workspace.py`) - precisa de
  validação com browser real antes de aplicar.
- **Medição de performance (real, harness AppTest, 10 seções)**: com
  cache 100% quente, troca de aba custa 0.05-0.07s em TODAS as seções -
  arquitetura de cache já construída pelas sessões anteriores confirmada
  funcionando como desenhado, nenhum N+1/recálculo evitável novo
  encontrado. "Lentidão" percebida em produção mais provável de vir de
  cold-cache real ou latência de rede fora do alcance deste sandbox
  (rede bloqueada por completo, confirmado com `curl` -> 403 em todo
  domínio externo testado) - nunca inventado número de produção.
- Arquivos: `ui/research_tab.py`, `coletor_local.py`.
- Testes novos: `tests/test_research_resumo_live_sync.py`, `tests/
  test_coletor_local.py`. Suite completa (24 arquivos, convenção do
  projeto - execução direta, não só pytest) + `compileall` + `pyflakes`
  limpos antes e depois.

## 2026-10-09 (FASE C — NEWS: modal editorial)

Sessão autônoma agendada (continuação da FASE 6, frente C) - redesenho
do modal de detalhe de notícia (`ui/news_tab.py:_abrir_card`), que o
Rodrigo descreveu como visualmente ruim e com conteúdo superficial. Ver
PROGRESSO.md pra auditoria completa do pipeline e evidências.

- **feat (resumo editorial)**: formato do resumo de IA mudou de 4 campos
  fixos numa linha cada (`O QUE ACONTECEU:`/`NÚMEROS:`/`IMPACTO:`/
  `PRÓXIMOS PASSOS:`, sempre mostrando "não informado" quando faltava
  dado) pra 2 blocos (`data/news.py:_PROMPT_SISTEMA_RESUMO`): `RESUMO`
  (3-5 parágrafos editoriais, proporcional ao conteúdo real) e `LEITURA
  DE MERCADO` (relevância pro investidor - ativos/setores afetados,
  separando fato de interpretação analítica), que o próprio modelo
  OMITE quando não há base (nunca mais um campo vazio). Parser novo
  `separar_secoes_resumo()` (ancorado em início de linha, não em
  substring - bug real pego pelos próprios testes) e filtro
  `_leitura_sem_base()` descartam qualquer "não informado" residual.
  Cache do Supabase (`resumos_ia_cache`) ganhou versão (`chave_news`
  agora prefixa "v2") pra nunca servir resumo no formato antigo pro
  modal novo - reprocessa 1x por grupo, nunca mais depois disso.
- **feat (síntese parcial, nunca finge acesso ao texto completo)**:
  quando só manchetes/snippets estão disponíveis (paywall/bloqueio em
  todas as fontes do grupo), `_gerar_resumo_grupo` marca
  `parcial=True` e a UI mostra uma nota discreta ("síntese com base nas
  informações públicas disponíveis...") em vez de inventar texto
  completo. Imagem nunca é atribuída nesse caminho (síntese mistura
  fontes, a foto seria arbitrária - comportamento já existente,
  mantido).
- **feat (capa + layout editorial)**: modal agora abre com imagem de
  capa em destaque (og:image já extraída junto do texto - MESMO
  download, zero requisição de rede extra, comportamento já existente
  só agora exposto no topo do modal) com fallback elegante (nome do
  veículo, nunca uma imagem genérica enganosa) quando não há foto
  confiável ou ela falha ao carregar. Manchete + 1 linha de metadados
  essenciais (selo com tooltip, veículo, hora, nº de fontes, link CVM
  quando houver) substituem o bloco antigo de selo+lista de "regras"
  soltas. Corpo em parágrafos com espaçamento/tipografia legível,
  LEITURA DE MERCADO destacada só por borda lateral (nunca caixa
  colorida competindo com o conteúdo), veículos/tickers/contexto de
  research movidos pro rodapé em fonte pequena - sem listas/divisores
  internos nem rótulos redundantes (era a crítica real do Rodrigo
  sobre o modal parecer "log de depuração"). CSS responsivo (breakpoint
  480px: capa 4:3 em vez de 16:9, fonte menor).
- **test**: 14 cenários novos (`tests/test_news_modal_editorial.py` +
  extensão de `tests/test_news_fase3.py`) cobrindo os 5 pedidos pelo
  Rodrigo (texto completo com imagem, só manchete/snippet, sem imagem,
  falha de extração, números relevantes preservados no prompt e no
  parser) + correspondência imagem-matéria entre grupos diferentes (uma
  foto nunca vaza pro grupo errado) + a "LEITURA DE MERCADO: não
  informado" sendo descartada mesmo se o modelo não seguir a instrução
  de omitir. Validado com harness Playwright isolado (imagem real,
  fallback sem imagem, e cenário parcial/manchetes-only) em 1280/768/
  390px - capturas no scratchpad da sessão.
- **Não confirmado em produção real** (sem acesso a Supabase/Groq/rede
  equivalente deste sandbox): se uma og:image real carrega e renderiza
  bem num navegador de verdade (o harness local só confirmou que o
  `onerror`/fallback dispara corretamente quando a imagem falha - rede
  do sandbox bloqueia hosts de imagem externos); se o Groq de produção
  de fato segue o formato RESUMO/LEITURA DE MERCADO na prática (prompt
  testado só com mocks, nunca com uma chamada real à API) - só o
  Rodrigo pode confirmar abrindo NOTÍCIAS em produção depois do deploy.

## 2026-10-09 (FASE 7 — SAÚDE DOS DADOS + piloto EUA + avaliação do X)

Sessão autônoma agendada, antecipando a rotina de 05:00 UTC (aba
RADAR) — ver PROGRESSO.md pra auditoria completa e matriz de
classificação de cada coletor. Rodou em paralelo (sem conflito
confirmado, zero arquivo em comum) com a sessão da FASE 6 acima.

- **feat (SAÚDE DOS DADOS)**: tabela nova `coletores_status` +
  `data/coletores_status.py` registram cada tentativa de coleta
  (execução ok/falhou, persistência ok/falhou, registros novos, erro) -
  até agora nenhum coletor registrava isso. Instrumentado em NEWS
  (`obter_top_mercado_tudo`), MERCADO (`_baixar_lote`), MACRO
  (`obter_ipca`/BCB + `obter_curva_pre`/ANBIMA) e CVM (`_ipe_ano`).
  Research (Genial/XP/Lives) e CALENDÁRIO ficam somente-leitura (lê
  dado já persistido, sem tocar nesses módulos - coordenação com a
  sessão paralela). `data/saude_dados.py:classificar_estado()` cobre 9
  estados (sucesso com/sem novidade, parcial, falha de execução, falha
  de persistência, dados desatualizados, fonte indisponível, não
  comprovado, nunca executado). Nova aba SAÚDE DOS DADOS (admin-only).
- **feat (piloto EUA — NVDA/AAPL/MSFT)**: `config.info_ativo(ticker)`
  cadastro unificado de mercado/país/moeda/símbolo - corrige
  `data/prices.py:_para_symbol_yf`, que colava ".SA" em TODO ticker sem
  sufixo (quebrava qualquer tentativa de ticker americano). Beta agora
  usa o índice certo por mercado (S&P500 pra NASDAQ/NYSE, não mais
  Ibovespa pra tudo). `formatar_valor_mercado` ganhou parâmetro `moeda`
  + faixa "tri". Tickers B3 de regressão (PETR4/VALE3/ITUB4/WEGE3)
  confirmados intactos. Timezone/status de pregão multi-mercado e
  fundamentos/notícias/CVM pra EUA NÃO implementados nesta sessão
  (infraestrutura antes de UI completa - ver BACKLOG.md).
- **docs (X como fonte de descoberta)**: pesquisa real confirmou que a
  API do X não tem mais tier gratuito pra dev novo desde 06/02/2026 e
  busca/descoberta exigiria tier pago específico ou Enterprise
  (US$42k+/mês) - não viável sem custo novo aprovado.
  `data/x_signals.py` criado ISOLADO e DESLIGADO (fora do grafo de
  import do app), define o contrato de dados (níveis de evidência,
  ciclo de vida do sinal, dedup por acontecimento) pra integração
  futura, sem simular conexão funcional.
- 42 testes novos (23 SAÚDE DOS DADOS, 12 ativos BR/US, 7 X) - 305/305
  passando, `compileall`/`pyflakes` limpos.

## 2026-10-09 (FASE 6 — auditoria dos coletores: Genial/Research Radar + CALENDÁRIO)

Sessão autônoma agendada, pedido explícito do Rodrigo (FASE 6). Partiu do
commit `45e2de2` (já em `main` — confirmado que a correção do ticker da
Genial com barra final, `_ticker_da_url_recomendacao`, já estava commitada
e testada, não refeita). Suite completa (17 arquivos de teste, todos
passando, sem nenhuma falha) e `compileall` confirmados ANTES e DEPOIS de
cada mudança — 12 cenários de regressão novos (7 em
`tests/test_research.py`/`tests/test_research_news_context.py`, 5 em
`tests/test_eventos_coleta.py`). Ambiente local sem `streamlit`/`pandas`/
etc. pré-instalados — criada venv Python 3.12 com
`pip install -r requirements.txt` pra rodar a suite de verdade (não só
sintaxe); `compileall` do sandbox também expôs que o Python 3.11 padrão
não entende as f-strings com aspas duplas aninhadas de `app.py`/
`ui/mercado_tab.py` (sintaxe PEP 701, só válida a partir do 3.12) — não é
bug (Streamlit Cloud roda 3.12+), só uma pegadinha do ambiente local.

- **fix (causa raiz real — Research Radar e "Genial: recomendação" na
  watchlist SEMPRE vazios em produção)**: `ui/research_tab.py` só sabia
  ler recomendação/preço-alvo/mudança da Genial de uma chamada AO VIVO
  (`obter_recomendacoes()`/`processar_recomendacoes`) — mas em produção
  (Streamlit Cloud) a Genial tem `tentar_coleta_automatica=False`
  (bloqueada por WAF, decisão de 2026-09-24), então essa chamada ao vivo
  SEMPRE retorna `[]` lá. Resultado prático: mesmo com `coletor_local.py`
  rodando de uma rede sem bloqueio e alimentando
  `research_recomendacoes_historico` de verdade (via
  `coletar_snapshot_genial`), a tela nunca tinha como mostrar esse dado —
  não é falta de dado, é a UI não saber ler a única fonte que sobrou
  acessível em produção. Corrigido com 2 pontas: (1)
  `data/research/historico.py:mudancas_hoje(casa)` (nova, cacheada) lê o
  histórico JÁ PERSISTIDO (sem nenhuma chamada à Genial) e reconstrói as
  mudanças de hoje comparando os 2 snapshots mais recentes por ticker —
  `render_research` agora combina isso com `processar_recomendacoes`
  (dedup por ticker+casa, prioriza o ao vivo quando disponível); (2)
  `_painel_watchlist` cai pro último snapshot persistido
  (`historico.ultimo_snapshot`, via wrapper cacheado
  `_ultimo_snapshot_cacheado`) quando a recomendação ao vivo não veio —
  mesmos campos (recomendação/preço-alvo/potencial), nunca inventa nada,
  só lê o que já foi salvo de verdade. Swing trade continua sem solução
  (nunca foi persistido em tabela alguma — ver BACKLOG.md, pendência
  nova). 7 testes de regressão novos (`tests/test_research.py`,
  `tests/test_research_news_context.py`).
- **fix (causa raiz real — coletor do CALENDÁRIO nunca avançava pros
  tickers do fim do universo)**: `data/eventos_coleta.py:coletar_evento`
  refazia RI+NEWS (rede, até ~20s cada tentativa) pra TODO ticker em
  TODA execução do coletor — mesmo os que já tinham um CONFIRMADO
  persistido (a maior confiabilidade possível, nada que RI/NEWS achem
  melhora isso). Com orçamento fixo de 5min
  (`_ORCAMENTO_TOTAL_S`) e um universo real de 84 tickers
  (`config.IBOVESPA_SETORES`), os primeiros tickers da lista (SEMPRE a
  MESMA ordem, `dict.keys()`) consumiam o orçamento inteiro só
  reconfirmando o que já sabiam — os tickers do final da lista NUNCA
  eram alcançados. Não é só lentidão: é estagnação permanente (a
  promessa do docstring, "o próximo run continua de onde parou", só era
  verdade se os já-resolvidos pulassem a parte cara). Corrigido com um
  atalho no início de `coletar_evento`: se já existe um CONFIRMADO
  persistido pro (ticker,período) pendente, retorna ele direto, sem
  nenhuma chamada de rede. ESTIMADO não ganha o atalho (ainda pode ser
  superado por um CONFIRMADO real). 5 testes de regressão novos
  (`tests/test_eventos_coleta.py`), incluindo um cenário com 20 tickers
  (15 já-CONFIRMADOS + 5 pendentes) confirmando que os 20 são processados
  e só os 5 pendentes de verdade chamam RI.
- **Investigado, sem bug de código confirmado — "Genial (Lives): última
  coleta 08/10 21:13" (stale)**: auditoria completa do pipeline
  (`data/research/genial_lives.py` — feed RSS, identificação de
  programa, dedup/upsert em `store.salvar_itens`) não encontrou nenhuma
  falha de parsing/dedup que impedisse `coletado_em` de avançar. Causa
  mais provável, documentada mas **não confirmável sem acesso aos logs
  reais do Streamlit Cloud** (rede deste ambiente bloqueia até o feed
  público do YouTube, 403 do proxy — não dá pra testar reachability
  real daqui): coleta de casas com `tentar_coleta_automatica=True`
  (Genial Lives inclui) só acontece como efeito colateral de alguém
  abrir a aba RESEARCH (`coletar_pendentes` dentro de `render_research`)
  — Streamlit Community Cloud hiberna o app sem visitas, então "última
  coleta" fica parada no último acesso real, não é um cron verdadeiro.
  Pendência registrada no BACKLOG.md: confirmar nos Logs do Streamlit
  Cloud se há tentativas falhando (erro real) ou se simplesmente não
  houve visitas à aba RESEARCH no período.
- **Reconfirmado, sem mudança**: `_ticker_da_url_recomendacao` (barra
  final na URL de recomendação da Genial) — já commitado em `45e2de2`,
  testado em `tests/test_research.py`. Não refeito.

## 2026-10-08 (FASE 5 — correções pós-auditoria: bug visual do NEWS + fidelidade dos resumos)

Sessão autônoma agendada, pedido explícito do Rodrigo (FASE 5). Partiu do
commit `4c87269` (já em `main`, fim do ciclo de 4 partes anterior). Suite
completa (249/249) confirmada ANTES de qualquer mudança.

- **fix (causa raiz real, não é repetição das 2 tentativas descartadas
  antes)**: card de notícia do feed editorial (`ui/news_tab.py`) tinha a
  linha de metadados (selo/veículo/hora/tickers/nº fontes/"↗ abrir") e o
  teaser de resumo cobertos pelo divisor do próximo item quando o texto
  quebrava pra 2+ linhas — bug real, já documentado no BACKLOG.md com 2
  tentativas anteriores descartadas (uma piorou e foi revertida).
  Reaberto só porque uma 3ª investigação, com harness Playwright isolado
  (dados sintéticos, CSS real, mesma técnica das sessões anteriores),
  encontrou uma causa raiz NOVA e mais profunda que a hipótese anterior
  ("stale ResizeObserver"): medindo a altura computada de CADA nível da
  árvore do Streamlit (não só o container mais externo), achei 2 causas
  reais e específicas — (1) o wrapper interno
  `stMarkdown > div[display:flex;flex-direction:row] > stMarkdownContainer`
  calcula a altura "auto" do flex container usando a largura ANTES do
  texto quebrar linha (bug de flexbox do Chromium com flex-row + filho
  único que quebra texto); (2) `[data-testid="stMarkdownContainer"]` do
  próprio Streamlit vem com `margin-bottom:-16px` embutido (serve pra
  compensar a margem de parágrafo `<p>` do markdown comum — nosso HTML é
  um `<div>` cru, sem `<p>`, então essa margem negativa só encolhe o
  container pai sem ter nada de verdade pra compensar). Corrigido com 2
  regras CSS escopadas só ao card de notícia (via `:has(.news-item-meta,
  .news-item-resumo)`, não mexe no resto do markdown do app): o wrapper
  flex vira `display:block` (único filho, visualmente idêntico) e a
  margem negativa é zerada nesse escopo. Validado com harness Playwright
  isolado, 390/768/1280px, screenshot antes/depois (texto de 1 e 2
  linhas, com e sem resumo) — zero sobreposição depois da correção,
  confirmado por medição de DOM (`getBoundingClientRect`) e visualmente.
- **fix (fidelidade dos resumos de NEWS)**: o prompt de resumo estruturado
  de notícias (`data/news.py:_PROMPT_SISTEMA_RESUMO`/
  `_PROMPT_SISTEMA_RESUMO_MANCHETES`) pedia 4 campos fixos (O QUE
  ACONTECEU/NÚMEROS/IMPACTO/PRÓXIMOS PASSOS) com instrução genérica de
  "nunca invente" — mas IMPACTO e PRÓXIMOS PASSOS são exatamente os 2
  campos mais propensos a especulação de um LLM (tende a preencher
  "impacto" com uma previsão plausível de mercado, e "próximos passos"
  com uma expectativa genérica, mesmo sem a fonte ter dito isso).
  Reforçado com regra explícita por campo (mesma lógica já usada no
  prompt do RESEARCH/Morning Call, `data/research/resumir.py`, que já
  era bem mais rigoroso nisso): IMPACTO só pode conter uma reação que a
  FONTE relata como já tendo acontecido, nunca uma previsão do resumo;
  PRÓXIMOS PASSOS só conta com data/ação explícita na fonte, nunca uma
  recomendação genérica; e proibição explícita de causa->consequência
  entre fatos que a fonte não conectou, consenso de mercado não citado,
  e hipótese tratada como fato. Formato/nomes dos 4 campos mantidos
  inalterados (o teaser do card e os testes dependem do formato exato).
- **Auditoria dos resumos de RESEARCH/Morning Call** (`data/research/
  resumir.py`): revisado o prompt real — já é bem mais rigoroso que o do
  NEWS (separação explícita FATO vs VISÃO DA CASA/ANALISTA vs LEITURA
  DO SISTEMA, proibição explícita de inventar preço-alvo/recomendação/
  causalidade/consenso, extração de preço-alvo/recomendação só quando
  EXPLÍCITO no texto via `_extrair_dados_estruturados`, nunca estimado).
  Nenhum problema de fidelidade encontrado nesse prompt — não alterado.
- **Cards de notícia / feed editorial** (item 4 da FASE 5): conferido
  antes de mexer — já está implementado (FASE 3): card compacto com
  foto (quando cacheada, nunca requisição nova por render), título,
  fonte, data/hora, resumo curto e tickers relacionados; Morning Call
  aparece cronologicamente intercalado no mesmo feed, em card próprio
  (`_cartao_live`/`_montar_feed`). Nada a mudar aqui.
- **fix (coleta/extração do Research, achado real)**:
  `data/research/genial.py:obter_recomendacoes` extraía o ticker com
  `it["url"].rsplit("/", 1)[-1]` - uma URL terminada em "/" (ex:
  `/acoes/PETR4/`) devolvia `""` como ticker, que nunca batia com
  nenhum ticker real em `ui/research_tab.py`, perdendo silenciosamente
  a recomendação/preço-alvo daquele papel (o próprio projeto já tinha
  esse cuidado em `data/research/xp.py:obter_texto_aberto`, só faltava
  aqui). Corrigido com `_ticker_da_url_recomendacao` (`rstrip("/")`
  antes do `rsplit`), com 2 testes de regressão novos em
  `tests/test_research.py` (unitário + fim-a-fim com `_buscar_next_data`
  mockado, confirmando que nenhum ticker perde nem embaralha dado).
  Demais arquivos de research/eventos (`genial_lives.py`, `store.py`,
  `historico.py`, `base.py`, `xp.py`, `eventos.py`, `eventos_coleta.py`)
  auditados linha a linha - sem outra falha de corretude confirmada.
  **Investigado, não alterado por falta de confirmação**: o regex que
  extrai ticker do LINK de um relatório (`_TICKER_NO_LINK`, distinto do
  bug acima) é case-sensitive (só casa `[A-Z0-9]`) - se a Genial usar
  minúsculas no slug da URL em algum caso real, perderia a atribuição
  do mesmo jeito, mas não há amostra real de URL salva no repo nem
  acesso de rede neste sandbox pra confirmar o formato; o fix em si é
  trivial (mesmo padrão de `.upper()` já usado em `xp.py`) mas não foi
  aplicado sem essa confirmação - pendência concreta pro Rodrigo
  confirmar em produção.

## 2026-10-08 (rotina autônoma, parte 4/4 — hardening final + investigação NEWS)

Sessão autônoma agendada (4ª e última parte do ciclo de hoje). Partiu do
commit `fa27dca` (já em `main`), lendo PROGRESSO.md/CHANGELOG.md/
BACKLOG.md das 3 partes anteriores pra não repetir investigação. Suite
completa (249/249) confirmada ANTES de qualquer mudança. HEAD estava
detached no início da sessão — resolvido com `checkout main` + `pull`
(mesmo padrão documentado em sessões anteriores), sem perda de trabalho.

- **Hardening**: `pyflakes` no repositório inteiro (não só arquivos
  tocados recentemente) achou 4 avisos reais — todos código morto, zero
  bug: import não usado em `data/ir_sources.py` (`_HEADERS`/`_TIMEOUT`,
  só `data/cvm.py` usa internamente), `MagicMock` sem uso em 2 arquivos
  de teste (`tests/test_prices.py`, `tests/test_news_fase3.py` — só
  `patch` é usado), variável local sem uso em
  `tests/test_ia_cache.py:test_7`. Corrigidos. Suite completa 249/249 e
  `compileall` confirmados limpos antes e depois.
- **Investigado, sem mudança de código (evidência insuficiente pra
  decidir a causa real, risco de piorar)**: dando sequência à auditoria
  visual Playwright pendente desde a parte 3/4 (NEWS/RESEARCH/TOP
  MERCADO/EQUITY/CALENDÁRIO ainda sem harness dedicado), construí um
  harness isolado pra `render_news` (feed editorial da aba NOTÍCIAS) com
  dados sintéticos e CSS real, nos 3 breakpoints. Achado visual real
  (confirmado em screenshot com zoom + medição de DOM, replicável após
  reload completo): a linha de metadados de cada card
  (`_meta_noticia_html`) aparece parcialmente coberta pelo divisor do
  próximo item quando o texto quebra pra 2 linhas — o `stElementContainer`
  do Streamlit que envolve esse `st.markdown` mede uma altura menor que o
  conteúdo real renderizado. Tentei 2 correções de CSS (forçar
  `height:auto` no container via `:has()`, e evitar a quebra de linha com
  `white-space:nowrap`+ellipsis na origem) — nenhuma resolveu a causa, e a
  segunda **piorou** visualmente (quase todo o conteúdo da linha sumiu) -
  revertida imediatamente, `git diff` confirmado limpo antes de seguir
  (nenhum resíduo no repositório). Documentado em detalhe no BACKLOG.md
  (mecanismo investigado, hipóteses, o que já foi tentado e descartado,
  pendência concreta de confirmação em produção real) em vez de forçar um
  fix sem entender a causa — risco real de regressão visual maior que o
  bug original. O estilo "wire" mais antigo (TOP MERCADO, bloco de NEWS
  da EQUITY) usa colunas de largura fixa com ellipsis (nunca quebra
  linha) e **não tem este problema** — confirmado lendo o código, não
  alterado.
- **Testes**: suite completa 249/249 (baseline e após as mudanças);
  `compileall`/`pyflakes` limpos no repositório inteiro.
- **Relatório consolidado do ciclo inteiro** (partes 1/4 a 4/4) escrito em
  PROGRESSO.md, seção "Rotina autônoma — ciclo de 4 partes, RELATÓRIO
  CONSOLIDADO (2026-10-08)".

## 2026-10-08 (rotina autônoma, parte 3/4 — feedback de carregamento no MERCADO)

Sessão autônoma agendada (3ª de 4 partes do ciclo). Partiu do commit
`86d70cd` (já em `main`), confirmando via `git log`/CHANGELOG.md/BACKLOG.md
o que as partes 1/4 e 2/4 já tinham corrigido hoje (testes, timezone da
curva pré, CVM mobile) pra não repetir investigação. Suite completa
(249/249) confirmada ANTES de qualquer mudança.

- **MERCADO/VISÃO GERAL (painel IBOVESPA + mercados globais) — feedback
  de carregamento ausente, mesma classe de bug já corrigida em
  CVM/NEWS/MACRO/RESEARCH (commit `9fd20a1`), mas `data/mercado.py`
  tinha ficado de fora daquela auditoria**: `obter_panorama_ibovespa()`
  (base de altas/baixas, termômetro, mais negociados, setorial e
  heatmap - MERCADO inteira e os painéis que VISÃO GERAL reaproveita de
  `ui/mercado_tab.py`) e `_baixar_lote_bruto`/`obter_mercados_globais`
  (painel MERCADOS GLOBAIS) faziam `yf.download` real com
  `show_spinner=False` e nenhum `st.spinner` manual no ponto de chamada
  - numa consulta fria (cache de 90s expirado), a tela ficava parada,
  sem nenhum aviso, até a resposta do Yahoo Finance chegar. Confirmado
  lendo o código (não hipótese): nenhum dos dois é chamado de dentro de
  um `st.fragment(run_every=...)` (confirmado com grep em todo o
  projeto - só `obter_cotacoes_lote`/`_baixar_lote`, função IRMÃ mas
  DIFERENTE, usada pelo ticker tape/watchlist/comparativo da EQUITY,
  vive dentro de fragments; é exatamente por isso que aquela outra
  função manteve `show_spinner=False` de propósito, pra não piscar a
  cada atualização automática - não tem esse risco aqui). Corrigido
  trocando `show_spinner=False` por um texto nos dois pontos certos
  (`obter_panorama_ibovespa`, `_baixar_lote_bruto`) - mesmo padrão já
  usado em `data/research/genial.py` (spinner no nível que faz a
  chamada de rede de verdade, não no wrapper que só filtra/agrega o
  resultado já cacheado).
  Arquivo: `data/mercado.py`.
- **Investigado, sem mudança de código** (evidência insuficiente pra
  reabrir, conforme regra desta rodada):
  - E-mail do usuário "some" do header: revisada a conta de largura das
    colunas do header (`app.py`, `col_user` 1.7/8.4 ≈ 20% da largura
    útil em 768px, chip a 0.68rem) depois da correção já aplicada numa
    sessão anterior - a matemática bate (cabe e-mails de tamanho normal
    antes do ellipsis entrar). Sem browser/produção real neste ambiente
    pra confirmar visualmente - permanece como pendência de confirmação
    visual, não como bug reaberto.
  - Acentuação em nomes de empresa (ex: "Dança" -> "Danca") em produção:
    nova varredura por `.encode`/`unicodedata.normalize`/ASCII-strip em
    todo o projeto - as únicas ocorrências (`cvm.py`, `news.py`,
    `news_setores.py`, `cvm_tab.py`) são funções `_sem_acento`/
    `_normalizar_busca` usadas SÓ pra tokenizar/comparar busca e dedup,
    nunca aplicadas ao texto exibido na tela. Nenhuma pista nova
    encontrada; segue como limitação específica do ambiente de produção
    (Streamlit Cloud), não reproduzível aqui - não alterado, conforme
    regra explícita de não especular.
  - Varredura geral por bugs P0/P1 adicionais (exceções silenciosas,
    N+1 novos, filtros padrão escondendo dado, cache sem indicação de
    stale): nenhum achado novo alem do item acima - `data/research`
    já expõe falha parcial de coleta via `st.warning` (`ui/research_tab.py`),
    filtros padrão de NEWS/RESEARCH/TOP MERCADO já abrem com tudo
    visível, `except Exception` remanescentes (`data/ia_cache.py`,
    `config.py`) são fallbacks documentados e intencionais.
- **Não feito** (falta de tempo nesta janela de ~1h; fica pro próximo
  ciclo): auditoria Playwright dedicada de NEWS/RESEARCH/TOP MERCADO/
  EQUITY/CALENDÁRIO nos 3 breakpoints (só MERCADO e CVM já receberam
  harness até aqui) e revisão de hierarquia visual das 9 abas.
- **Testes**: suite completa 249/249 (baseline e após a mudança);
  `compileall`/`pyflakes` limpos nos arquivos tocados e relacionados
  (`data/mercado.py`, `ui/mercado_tab.py`, `ui/visao_geral.py`, `app.py`).
  Sem rede neste sandbox (mesma limitação de sessões anteriores) - a
  mudança é só `show_spinner` (texto em vez de `False`), que não afeta
  retorno/lógica nenhuma função (confirmado: `tests/test_mercado.py`
  mocka `yf.download` e os 11 testes continuam passando sem alteração).

## 2026-10-08 (rotina autônoma, parte 2/4 — confiabilidade de dados + mobile real)

Sessão autônoma agendada (2ª de 4 partes do ciclo). Partiu do commit
`de8eae8` (já em `main`), lendo PROGRESSO.md/CHANGELOG.md/BACKLOG.md da
parte 1/4 pra não repetir investigação já feita. Suite completa (249
testes) confirmada passando ANTES de qualquer mudança (baseline limpo,
sem regressão herdada). Duas correções, ambas reproduzidas de verdade
antes de alterar código (não hipótese):

- **MACRO (curva pré ANBIMA) — rótulo "Hoje"/"Última" e janelas de
  comparação usavam o fuso do SERVIDOR, não o de Brasília**:
  `ui/macro_tab.py:_painel_curva_pre` calculava `hoje = date.today()`
  (fuso do processo - UTC no Streamlit Cloud). Reproduzido
  analiticamente (simulação de horário real): entre 21h e 23h59 no
  horário de Brasília, `date.today()` já retorna o dia seguinte em UTC -
  nessa janela diária, a curva publicada HOJE pela ANBIMA seria rotulada
  "Última" por engano (a comparação `data_ref_hoje.date() == hoje`
  falha), e as janelas "1 semana atrás"/"1 mês atrás" ficariam
  deslocadas em 1 dia. Mesma classe de bug já corrigida em
  `data/eventos.py:periodo_pendente` nesta mesma data por outra sessão -
  só não tinha sido replicada aqui. Corrigido com
  `datetime.now(data.macro.TZ).date()` (America/Sao_Paulo, mesmo fuso já
  usado no resto do projeto). Validado: teste direto da comparação
  `eh_hoje` com dado sintético confirma `True` quando a publicação é
  realmente de hoje em BRT; AppTest do painel sem exceção.
- **CVM (tabela DATA/TICKER/TIPO/ASSUNTO) — texto sobrepondo colunas
  vizinhas em mobile/tablet**: reproduzido com Playwright/Chromium REAL
  (não AppTest - harness isolado rodando `ui/cvm_tab.render_cvm` com
  dados sintéticos, igual ao padrão já usado pra MERCADO numa sessão
  anterior) nos 3 breakpoints (390/768/1280px). A 390px, DATA/TICKER (e
  o badge de TIPO) ficavam visualmente sobrepostos uns aos outros, linha
  a linha - tabela ilegível. A 768px, data e ticker colavam sem espaço
  ("08/10/2026PETR4"). Causa raiz: `.cvm-data`/`.cvm-ticker` eram as
  ÚNICAS peças da tabela sem `overflow:hidden`/`text-overflow:ellipsis`
  (o botão de assunto e o cabeçalho já tratavam disso) - em telas
  estreitas, onde `st.columns` não empilha, só encolhe (CSS global
  `min-width:0`), o texto `white-space:nowrap` sem contenção vazava
  visualmente para a coluna seguinte. Corrigido aplicando a mesma técnica
  já usada em todo o resto do app (ellipsis + `overflow-x:hidden` no
  bloco de colunas como rede de segurança); pesos de coluna também
  rebalanceados (`_COLS`: de `[9,8,16,55]` pra `[12,10,14,50]` - TIPO
  tinha folga de sobra, realocada pra DATA/TICKER sem reduzir ASSUNTO).
  Confirmado com nova screenshot nos 3 breakpoints: zero sobreposição,
  zero scroll horizontal, tablet/desktop com data+ticker completos.
- **Investigado e descartado** (não é bug, não alterado): varredura de
  todos os outros `st.columns` com pesos fixos do projeto
  (`calendario_tab.py`, `news_tab.py`, `graficos.py`, `paineis.py`,
  `app.py`) em busca do mesmo padrão (`white-space:nowrap` sem
  `overflow`/`ellipsis`) que causou o bug da CVM - nenhum outro caso
  encontrado; os demais têm ou proporções bem mais folgadas (`[4,1]`,
  `[3,1]`) ou já tratam overflow corretamente (NEWS, auditado numa
  sessão anterior com o mesmo método).
- **Nota de ambiente**: mesma limitação de sessões anteriores - rede
  deste sandbox bloqueia Yahoo Finance/B3/ANBIMA/CVM (confirmado de novo
  nesta sessão com teste direto de conectividade), então toda validação
  visual usou harness Playwright isolado com dados sintéticos plausíveis
  (fora do `app.py` real, sem login), mesmo padrão já documentado.
  Python 3.12 (`/tmp/venv312`, recriado nesta sessão - efêmero).
- **Testes**: suite completa 249/249 (baseline e após cada mudança);
  `compileall`/`pyflakes` limpos nos arquivos tocados; validação visual
  real via Playwright/Chromium (pré-instalado) nos 2 bugs encontrados,
  antes E depois da correção (evidência de before/after, não só
  "renderiza sem exceção").
- Não fiz (falta de tempo nesta janela de ~1h, ficam pro próximo ciclo):
  auditoria visual formal (signal→context→detail) das 9 telas; revisão
  visual com dados mockados de NEWS/RESEARCH/TOP MERCADO/EQUITY/
  CALENDÁRIO nos 3 breakpoints (só MERCADO e agora CVM receberam harness
  dedicado até aqui).

## 2026-10-08 (rotina autônoma, parte 1/4 — confiabilidade de testes)

Sessão autônoma agendada (ciclo de 4 partes). Retomou exatamente o
ponto deixado pela sessão anterior: `tests/test_eventos.py` tinha 10
falhas confirmadas como pré-existentes (não regressão) ao rodar via
`pytest`, com a causa raiz ainda não investigada.

- **`tests/test_eventos.py` quebrava sob `pytest` (10 testes) — causa
  raiz confirmada e corrigida**: o arquivo foi escrito pra rodar via
  `python tests/test_eventos.py`, com um mock global de
  `obter_cnpj` aplicado só dentro do bloco `if __name__ == "__main__"`.
  Esse mock ficou necessário desde 2026-10-08 (correção anterior em
  `data/eventos.py:periodo_pendente`, que passou a checar
  `obter_cnpj(ticker)` antes de calcular qualquer prazo). Rodando via
  `pytest` (que nunca executa o bloco `__main__`), todo teste chamava o
  `obter_cnpj` REAL — sem rede/dados locais neste runner, sempre
  devolve `None` — fazendo `periodo_pendente` devolver `None` sempre e
  `calcular_proximo_resultado` devolver `None` pra qualquer ticker,
  quebrando 10 testes com `TypeError: 'NoneType' object is not
  subscriptable`. Corrigido com uma fixture `pytest.fixture(autouse=True)`
  que replica o mesmo default do runner `__main__` (CNPJ fake mapeado
  por padrão); o teste que cobre o caso real "ticker sem CNPJ" segue
  funcionando porque o `with patch.object(...)` local dele prevalece
  enquanto ativo. Nenhuma mudança em código de produção — o bug era só
  do arnês de teste, não de `data/eventos.py`. Suite completa:
  233/243 → **249/249** (os 6 testes "extras" vieram só do recount do
  pytest depois do fix, não de testes novos).
- **Curva pré (ETTJ, MACRO) — investigação da legenda sobreposta/cortada
  (item do BACKLOG)**: reproduzida com Playwright/Chromium (dados
  sintéticos, já que a rede bloqueia a ANBIMA aqui) nos 3 breakpoints
  (390/768/1280px), usando o layout real de
  `ui/macro_tab.py:_painel_curva_pre`. **Não reproduziu** — o Plotly
  encolhe a área do gráfico pra caber a legenda (que quebra em 2-3
  linhas em telas estreitas) dentro da altura declarada, sem clipping
  visível em nenhum breakpoint. Não alterado o código (nada a
  corrigir sem reprodução); BACKLOG.md atualizado com o resultado da
  investigação e uma hipótese não testável aqui (painel
  redimensionado manualmente abaixo do necessário no workspace
  modular, que exige sessão autenticada real).
- **Nota de ambiente**: mesma limitação de sessões anteriores — rede
  deste sandbox bloqueia Yahoo Finance/B3/ANBIMA/RSS, então toda
  validação visual usou dados sintéticos plausíveis via harness
  isolado (Playwright + Chromium pré-instalados, plotly.js embutido
  inline pra não depender de CDN). Suite de testes/`compileall`/
  `pyflakes` rodados em Python 3.12 (venv dedicado, `/tmp/venv312` —
  o projeto usa sintaxe de f-string que exige 3.12+, sandbox vem com
  3.11 por padrão).

## 2026-10-08 (continuação — UX/hierarquia/mobile/performance percebida)

Sessão autônoma agendada, continuação da sessão anterior (mesmo dia -
calendário/botão de login mobile já resolvidos, não repetidos aqui).
Foco: revisão crítica de UX nas 9 telas + responsividade real
(Playwright 390/768/1280px) + feedback de carregamento.

- **Feedback de carregamento ausente no app inteiro** (`data/cvm.py`,
  `data/news.py`, `data/macro.py`, `data/research/genial.py`): todo
  `@st.cache_data` do projeto usava `show_spinner=False` sem exceção -
  numa consulta fria (CVM, notícias, research, séries macro, todas com
  TTL de 20min-24h e fetch de rede real), a tela ficava literalmente
  parada, sem spinner nem texto, até o dado chegar (achado real: zero
  ocorrências de `st.spinner` nas camadas de dado do projeto todo).
  Adicionado texto de spinner (`show_spinner="buscando notícias…"`,
  etc.) exatamente nas funções que: (a) fazem fetch de rede de verdade
  (não só leitura de Supabase já cacheada) e (b) NÃO vivem dentro de um
  `st.fragment(run_every=...)` de auto-atualização (só 4 lugares no
  app inteiro - ticker tape, watchlist do header, comparativo da
  watchlist em EQUITY, painel PREÇOS - nenhum deles chama essas
  funções), pra nunca piscar o spinner a cada refresh periódico.
  Conferido um a um: funções já cobertas por um `st.spinner(...)`
  manual no ponto de chamada (resumo de documento CVM, resumo de
  notícia, calendário, coleta de relatórios pendente) foram
  deliberadamente DEIXADAS de fora pra não duplicar/aninhar spinner com
  texto diferente no mesmo carregamento.
- **MERCADO/MACRO/VISÃO GERAL: botão "↺ RESTAURAR LAYOUT" cortava em
  QUALQUER tela abaixo de ~800px de conteúdo, tablet incluído, não só
  celular** (`ui/workspace.py:renderizar_workspace`) — bug real
  confirmado com Playwright (390/768/1280px, harness com dados
  mockados já que a rede deste sandbox bloqueia Yahoo/B3/RSS - ver nota
  de ambiente abaixo): o botão vivia num `st.columns([5, 1.3])` ao lado
  da dica de arrastar — uma FRAÇÃO da largura, não um valor fixo, então
  "RESTAURAR LAYOUT" (19 caracteres) nunca cabia nos ~20% de coluna
  reservados a ele abaixo de ~800px, virando "RESTAURAR ..." cortado e
  inútil. Removida a divisão em colunas: dica em cima (some de todo
  abaixo de 640px — nessa largura o workspace já cai pro fallback
  empilhado, arrastar/redimensionar não existe mais, a dica ficaria
  descrevendo uma interação indisponível), botão embaixo, largura
  total sempre — não depende de nenhum breakpoint específico, funciona
  igual em qualquer largura. Afeta as 3 abas que usam o workspace
  modular (MERCADO, MACRO, VISÃO GERAL).
- **MERCADO (painel DESEMPENHO SETORIAL): rótulo de % cortava na borda
  do gráfico em telas estreitas + nome de setor comprido cortava na
  borda ESQUERDA em tablet/desktop** (`ui/mercado_tab.py:_painel_setorial`)
  — 2 bugs reais confirmados com Playwright (mesmo harness mockado):
  (1) o texto "+X,XX%" de cada barra (`textposition="outside"`) não
  tinha folga reservada no eixo X pra caber depois da última barra em
  containers estreitos — corrigido com uma folga fixa de 55% sobre o
  maior valor absoluto do dia (pra ambos os lados, setor pode estar em
  alta OU baixa) + `cliponaxis=False` como rede de segurança; (2) nomes
  de setor mais longos ("Petróleo e Gás", "Materiais Básicos")
  cortavam na borda esquerda do painel mesmo em 768/1280px porque o
  `margin.l` fixo do layout nunca foi pensado pra reservar espaço pro
  rótulo de categoria — corrigido com `automargin=True` no eixo Y
  (Plotly calcula o espaço de verdade a partir do texto mais largo).
  Esse painel é reaproveitado por VISÃO GERAL também (mesma função,
  `ui/visao_geral.py:REGISTRO_PAINEIS`) — o fix vale pras duas abas.
  Limitação conhecida: a 390px (celular), "Petróleo e Gás" ainda perde
  1 caractere ("'etróleo e Gás") — a largura disponível ali (~300px,
  descontado o espaço do próprio rótulo) é estreita demais pro rótulo
  mais longo do conjunto caber inteiro ao lado de uma barra+texto
  legíveis; não persegui esse último caractere pra não gastar o tempo
  da sessão num detalhe cosmético de 1 painel (dado continua
  identificável - "etróleo e Gás" + a barra colorida ao lado).
- **Nota de ambiente**: rede deste sandbox bloqueia Yahoo Finance/B3/
  RSS/sites de research (confirmado: toda tentativa de fetch real
  nessas fontes retornou indisponível) — validação visual real das
  telas com DADO DE VERDADE não foi possível aqui (mesma limitação já
  documentada em sessões anteriores, ver nota de 2026-09/10 em
  PROGRESSO.md sobre harness Playwright com dados mockados). Contornado
  com 2 harnesses Playwright isolados (fora do app.py real, sem login):
  um importando os `render_*` de verdade contra a rede real (confirma
  ausência de overflow horizontal e exercita os estados vazio/erro,
  que acabaram sendo o que a rede bloqueada mostrou de qualquer jeito);
  outro com `data.mercado`/`data.ibovespa` substituídos por dados
  sintéticos plausíveis (só pra MERCADO, onde estavam os 2 bugs reais
  acima) pra validar tabelas/gráfico/treemap com conteúdo de verdade
  nos 3 breakpoints. Mesmo venv Python 3.12 (`/tmp/venv312`) das
  sessões anteriores, por causa da mesma sintaxe de f-string aninhada
  que exige 3.12+.
- **Testes**: suite completa (17 arquivos, 243 testes) rodada em Python
  3.12 - 233 passam, 10 falham em `tests/test_eventos.py`
  (`calcular_proximo_resultado` retornando `None` em vez de dict em
  alguns cenários de leitura de evento persistido) - confirmado que as
  10 falhas já existiam ANTES desta sessão (mesmo resultado rodando os
  testes no HEAD limpo, `ab4ca56`, sem nenhuma mudança minha) - não são
  regressão deste ciclo, ficam registradas aqui pro próximo ciclo
  investigar a causa raiz. `compileall` limpo em todos os arquivos
  tocados.
- Não fiz (falta de tempo nesta janela de ~1h, ficam pro próximo
  ciclo): revisão visual completa de NEWS/CVM/RESEARCH/TOP MERCADO/
  CALENDÁRIO/EQUITY nos 3 breakpoints com dados mockados (só MERCADO
  recebeu harness mockado dedicado nesta sessão - as outras abas só
  foram validadas contra a rede real bloqueada, que mostrou os estados
  vazio/erro mas não o layout com conteúdo real); auditoria de
  hierarquia visual (itens 1-9 do pedido original - VISÃO GERAL como
  primeira impressão, EQUITY como experiência de análise, NEWS como
  leitura editorial, etc.) não foi abordada por falta de tempo depois
  do trabalho de responsividade/loading state, que achei ter maior
  impacto imediato (bugs reais confirmados, cross-tela) do que
  reorganização de hierarquia sem bug concreto por trás.

## 2026-10-08 (auditoria de confiabilidade/UX/responsividade — rotina autônoma)

Sessão autônoma agendada, focada na suspeita de que o CALENDÁRIO
mostrava cobertura baixa (2-3 empresas) + responsividade mobile real.

- **CALENDÁRIO: causa real da "cobertura baixa" identificada — não é
  bug de coleta/parsing/dedup** (`ui/calendario_tab.py:_painel_agenda`):
  auditei o pipeline completo (fonte CVM → `_mapa_ticker_cnpj` → IPE →
  `periodo_pendente` → `calcular_calendario` → snapshot → UI). A fonte
  cobre normalmente as ~84 empresas de `config.IBOVESPA_SETORES` — o
  que o usuário via era o filtro padrão da UI (MINHA WATCHLIST) somado
  à watchlist padrão de quem nunca editou (`config.TICKERS_PADRAO`, só
  3 tickers: PETR4/VALE3/ITUB4). Não mudei filtro/fonte/dado algum (só
  mascararia o sintoma ou inflaria contagem artificialmente, ambos
  proibidos) — adicionei uma legenda de 1 linha no painel, visível só
  quando o filtro é MINHA WATCHLIST, mostrando o tamanho real da
  watchlist e quantas empresas o TODOS cobre. Testes novos (22-23 em
  `tests/test_calendario_ui.py`) travam o texto exato e que ela some
  fora desse filtro.
- **Mobile: botão ENTRAR COM GOOGLE cortava/vazava em telas estreitas**
  (`auth.py:tela_apresentacao`) — bug real confirmado com Playwright
  (390/768/1280px, Streamlit rodando em Python 3.12, já que este
  sandbox tem 3.11 por padrão — ver nota de ambiente abaixo): o botão
  vivia dentro de `st.columns([1,1,1])` pra ficar centralizado no
  desktop, o que o espremia em 1/3 da largura do painel (~100px a
  390px) — "ENTRAR COM GOOGLE" não cabia. Removida a coluna (a própria
  div do botão já tinha `max-width:320px`); a centralização real
  (achado 2: `justify-content:center` no wrapper nunca fazia efeito,
  porque o filho de fato é `div[data-testid="stButton"]`, que já
  preenche 100% da linha sozinho) passou pro `margin:0 auto !important`
  no próprio botão. Validado visualmente nos 3 breakpoints (screenshots
  antes/depois, botão centralizado e texto completo nos 3).
- **Pills sem quebra de linha em telas estreitas, fora de CALENDÁRIO/
  RESEARCH/NEWS/paineis.py** (`style.css`): a correção de flex-wrap das
  pills (`st.pills`/`segmented_control`) já existia, mas duplicada
  identicamente em 4 arquivos — nunca chegou em MACRO/MERCADO/TOP
  MERCADO/VISÃO GERAL, que também usam pills e tinham o mesmo bug.
  Centralizada em `style.css` (infra compartilhada, pedido explícito
  de preferir isso a regra por aba); removidas as 4 cópias duplicadas
  (`ui/calendario_tab.py`, `ui/research_tab.py`, `ui/paineis.py`,
  `ui/news_tab.py` — a última ficou sem `_injetar_css`/`_CSS_RESEARCH`
  nenhum, já que isso era todo o conteúdo).
- **Nota de ambiente**: este sandbox de auditoria tem Python 3.11.17
  por padrão, mas o projeto usa sintaxe de f-string com aspas aninhadas
  (`app.py`, `ui/mercado_tab.py`) que exige Python 3.12+ (PEP 701) —
  `compileall`/testes desses 2 arquivos falham aqui por isso, não por
  regressão (confirmado compilando com `python3.12` explícito, sem
  erro). Validação real (testes, `compileall`, Playwright) rodou num
  venv Python 3.12 criado só pra esta sessão.
- **Testes**: suite completa (17 arquivos) verde em Python 3.12,
  incluindo os 2 novos de `test_calendario_ui.py`; `test_mercado.py`
  também passa em 3.12 (falha só em 3.11 pelo motivo acima).
  `compileall`/pyflakes limpos nos arquivos tocados.
- Não fiz (falta de tempo/risco maior que o ganho, ficam pro próximo
  ciclo): revisão visual completa das 9 abas (Prioridade 2 do pedido —
  só o achado do CALENDÁRIO foi tratado); validação visual real das
  abas autenticadas (EQUITY/MACRO/MERCADO/...) — exigem login Google
  real, não automatizável neste sandbox; só a tela de login/apresentação
  (pública, sem auth) foi validada ao vivo no navegador.

## 2026-10-08 (chore: harden post-v1 terminal — FASE 8/9)

Continuação controlada da melhoria contínua, partindo do estado
validado da rodada anterior (NÃO repete a auditoria de lá). Fecha os
itens que tinham ficado em BACKLOG.md por falta de tempo/escopo:

- **N+1 de cotação corrigido na sidebar e no comparativo da EQUITY**
  (`app.py:_fragmento_watchlist`, `_painel_comparativo_watchlist`):
  os 2 últimos pontos que ainda chamavam `data/prices.py:obter_cotacao`
  1x por ticker num loop agora usam `data/mercado.py:obter_cotacoes_lote`
  (já existente, já testado) — 1 única requisição em lote. No
  comparativo, `obter_indicadores` (P/L, P/VP, DY) **continua** por
  ticker de propósito: vem de `yf.Ticker().info`, que o yfinance não
  oferece em lote — já cacheado 12h por ticker, custo real de rede raro.
- **Coluna `modelo` do cache global de IA deixa de ficar sempre vazia**
  (`data/ia_cache.py:resumos_ia_cache`, sem alterar `ia_cache.py` em
  si): `data/research/resumir.py:resumir_com_groq` já calculava
  internamente qual dos 2 modelos (principal/fallback) de fato gerou o
  resumo (`usou_fallback`) mas descartava essa informação (`_`) antes
  de chegar no dict salvo — agora propaga o modelo REAL (nunca
  presumido; `None` quando genuinamente não disponível, nunca um
  "chute"). `data/news.py:_gerar_resumo_grupo` (sem fallback de modelo,
  sem ambiguidade) também passa a reportar o modelo usado.
- **Testes de integração do motor de dedup de NEWS**
  (`tests/test_news_dedup.py`, novo): `_agrupar`/`_mesmo_grupo` sem
  nenhuma cobertura antes — cobre notícias equivalentes fundindo por
  texto/entidade/título idêntico, notícias distintas (mesma empresa,
  empresas diferentes) ficando separadas, cadeia de títulos mudando
  gradualmente sem fragmentar, e propagação de `relevante`/`ao_vivo`
  pro grupo. Documenta também (teste explícito, não um "bug" alterado)
  uma característica real da heurística: o nome da própria empresa
  sozinho (capitalizado, 5+ letras) já conta como "entidade em comum"
  dentro da janela de 24h.
- **Testes de `_bloco_contexto_research`** (`tests/test_news_contexto_research.py`,
  novo): integração NEWS→RESEARCH dentro do dialog da notícia (FASE 3)
  sem nenhum teste direto antes — cobre contexto correto, ausência de
  contexto, múltiplos tickers com limite, fallback quando nenhum ticker
  da notícia está na watchlist, fonte indisponível, e que nunca fabrica
  potencial/preço-alvo ausente.
- **Código morto removido**: `config.obter_modelo_groq()` (wrapper fino
  de 1 linha, ficou sem nenhum chamador depois da correção da coluna
  `modelo` acima).
- Investigado e **deliberadamente não alterado** (ver BACKLOG.md,
  "Auditoria 2026-10-08 (FASE 8)", com prioridade/impacto/esforço):
  link CVM→CALENDÁRIO (bloqueado por restrição real de ordenação do
  nav do Streamlit, não é "pequeno"), `_layout_grafico_escuro`
  duplicado (sem bug ativo), chave de `session_state` compartilhada
  entre MERCADO/VISÃO GERAL (confirmada empiricamente, mas é UX — nunca
  mostra dado errado — decisão de produto), `_cache_eventos()` sem
  poda (auditado, crescimento desprezível pra terminal pessoal, seguro).

Validação: suíte completa (17 arquivos, 3 novos) + `compileall` +
`pyflakes` (repo inteiro) limpos. Sem acesso a browser real neste
ambiente — mesma limitação já documentada; os 2 pontos de N+1
corrigidos vivem em closures de `app.py` que dependem de login real
(`auth.py`, "impossível de automatizar", mesma decisão de fases
anteriores) e por isso não têm harness `AppTest` dedicado — a correção
é a mesma função já testada (`obter_cotacoes_lote`, `tests/test_mercado.py`
da rodada anterior) em 2 pontos de chamada adicionais, confirmados por
revisão de código (compatibilidade de campos) + `compileall`/`pyflakes`.

## 2026-10-08 (fix/feat/perf/test: ciclo de melhoria contínua pós-FASE 3)

Auditoria completa (leitura real do código, não só do relatório da fase
anterior) em NEWS/RESEARCH/MERCADO/EQUITY/VISÃO GERAL/MACRO/CVM/
CALENDÁRIO, seguida de correção autônoma dos achados de maior impacto.
Detalhe completo das decisões em PROGRESSO.md; itens revistos e
deixados pra depois em BACKLOG.md ("Auditoria 2026-10-08").

- **CALENDÁRIO não fabrica mais PRAZO_CVM pra ticker sem CNPJ mapeado**
  (`data/eventos.py:periodo_pendente`): BDR estrangeiro (MELI34 etc,
  nunca protocola ITR/DFP na CVM nesse regime) parava de ser
  distinguido de uma empresa CVM-regulada que só ainda não tem
  documento no período — agora checa `obter_cnpj(ticker)` antes de
  calcular prazo, mesma limitação já documentada pra aba CVM.
- **"nan" literal corrigido** em `data/cvm.py:obter_documentos_cvm`
  (`data_referencia` vindo do CSV da CVM como `float('nan')`, campo
  vazio, aparecia como "(ref. nan)" no CALENDÁRIO → HISTÓRICO —
  `bool(nan)` é `True` em Python, escapava do filtro antigo).
- **Fuso horário do CALENDÁRIO corrigido pra America/Sao_Paulo**
  (`data/eventos.py`, `ui/calendario_tab.py`): `date.today()` usava o
  fuso do servidor (UTC no Streamlit Cloud) — perto da meia-noite UTC
  (~21h BRT) considerava um trimestre encerrado ~3h antes da hora real
  e destacava a célula de HOJE errada por até 3h todo dia.
- **CVM para de reescrever a watchlist inteira no Supabase a cada
  clique**: `obter_documentos_cvm`/`obter_documentos_watchlist`
  (`data/cvm.py`) agora cacheados (`st.cache_data`, mesmo TTL de 6h da
  fonte) — a aba roda dentro de `@st.fragment` desde 2026-10-01, e cada
  clique em filtro/pill/busca reexecutava o upsert inteiro mesmo sem
  documento novo.
- **CALENDÁRIO ganha `@st.fragment`** (`ui/calendario_tab.py`):
  navegação de mês/seleção de dia/pills de CONTEXTO disparavam rerun
  da página inteira a cada clique — mesmo padrão já corrigido em
  CVM/RESEARCH/TOP MERCADO/NEWS.
- **Variação do CDI na VISÃO GERAL deixa de ser fabricada**
  (`ui/visao_geral.py:_painel_mercado_agora`): o card "DI (CDI anual.)"
  mostrava sempre "+0,00%" fixo (hardcoded, nunca calculado) — agora
  calcula a variação real (p.p.) entre as 2 últimas leituras do CDI
  anualizado; sem leitura suficiente mostra "—", nunca mais um número
  inventado.
- **N+1 de cotação corrigido no header (ticker tape) e na VISÃO GERAL**
  (`data/mercado.py:obter_cotacoes_lote`, nova função, reaproveita
  `_baixar_lote`/`_linha_papel` já usados por `obter_panorama_ibovespa`):
  `app.py:_ticker_tape` e `ui/visao_geral.py:_painel_watchlist_compacta`
  faziam 1 `yf.Ticker().fast_info` POR TICKER da watchlist, sequencial —
  agora é 1 única requisição em lote. Sidebar/EQUITY comparativo ainda
  não migrados (ver BACKLOG.md — também buscam indicadores por ticker).
- **Rótulo "atraso de ~15 min" da EQUITY passa a respeitar pregão
  fechado** (`app.py`): fora do horário de pregão (fim de semana/
  feriado/após 17h) misturava "hora em que a página renderizou" com
  "hora real da cotação" — agora mostra "cotação de fechamento (mercado
  fechado)" usando `_pregao_esta_aberto` (já existia, só não era
  reaproveitada aqui).
- **Morning Call/lives da Genial: `data` deixa de vir em UTC crua**
  (`data/research/genial_lives.py`): vídeo publicado perto das 21h+ BRT
  (típico do "Fechamento de Mercado") caía no dia UTC seguinte —
  `publicado_em` (hora completa) continua em UTC, mas `data` (usada por
  retenção/filtro/selo NOVO do Research Radar) agora vem da conversão
  pro fuso de Brasília. Coleta também isolada por item (1 vídeo
  malformado não derruba os demais, mesmo padrão de `xp.py`).
- **NEWS ganha `@st.fragment` no ponto de entrada inteiro**
  (`ui/news_tab.py:render_news`): só o feed interno era fragment — os
  pills de ticker/selo e o botão VER MAIS, fora dele, continuavam
  disparando rerun da página inteira (e reconsultando Supabase) a cada
  clique. Mesmo padrão já usado em RESEARCH.
- **Código de contrato futuro (WDOV26/WINV26 etc) para de ser marcado
  como ticker** nas tags de notícia do TOP MERCADO (`data/news.py:
  _tickers_no_titulo`): filtra pelo sufixo numérico REAL de ticker B3
  (ação/unit/BDR), não só "4 letras + 1-2 dígitos".
- **Histórico de recomendação exposto na UI** (`ui/research_tab.py`):
  `data/research/historico.py:historico_ticker` existia só na camada de
  dado desde a fase RESEARCH original — agora aparece num expander
  fechado por padrão na watchlist, quando há 2+ snapshots.
- **Bloco "CONTEXTO RECENTE · NEWS" deixa de repetir por relatório**
  (`ui/research_tab.py:_painel_watchlist`): ticker com 3-4 relatórios
  com resumo já cacheado repetia o mesmo bloco de notícias 3-4 vezes —
  agora aparece 1x por ticker, depois do loop de relatórios.
- **"—" de potencial ausente deixa de aparecer verde**
  (`ui/research_tab.py`): `(potencial or 0) >= 0` classificava a
  ausência de dado como "alta" (span verde); agora só classifica
  alta/baixa quando há potencial real.
- **HTML não escapado corrigido** em 2 pontos de `ui/research_tab.py`
  (recomendação/status vindos da Genial) — mesmo tratamento que
  `ui/news_tab.py` já aplicava pro mesmo tipo de dado.
- **Testes novos** (nenhum arquivo quebrado — suíte inteira + compileall
  seguem verdes): `tests/test_cvm.py` (zero cobertura antes),
  `tests/test_mercado.py` (zero cobertura antes — inclui regressão do
  bug "+NaN%" do treemap já documentado), `tests/test_news_tickers.py`,
  `tests/test_news_relevancia.py` (motor de relevância/dedup/score de
  `data/news.py`, zero cobertura direta antes), + extensões em
  `tests/test_eventos.py`, `tests/test_research_fase3.py`,
  `tests/test_research_news_context.py`. Validado também via harness
  AppTest (scratchpad, fora do repo) nas 6 telas tocadas — sem exceção,
  sem acesso a browser real neste ambiente (mesma limitação documentada
  em fases anteriores).
- **Docs**: nova seção CALENDÁRIO em MANUAL.md (não existia desde que a
  aba foi criada); docstring desatualizado de `ui/workspace.py`
  corrigido (dizia que VISÃO GERAL ainda não tinha migrado pro
  workspace modular — já tinha, desde a ETAPA 5).

## 2026-10-08 (feat: FASE 3 — feed editorial NEWS + integração RESEARCH)

- **NOTÍCIAS vira um feed editorial** (`ui/news_tab.py`): cada item vira
  um card com foto (quando disponível), título, veículo/hora/ticker e
  um teaser de 2-4 linhas do resumo — tudo isso **só quando já estiver
  cacheado por algum uso anterior** (leitura em lote,
  `data/ia_cache.py:obter_varios` + `data/news.py:obter_resumos_prontos`
  — 1 única query pra tela inteira, nunca 1 chamada de rede/IA por
  card). Item sem imagem cacheada mostra um fallback discreto (iniciais
  do veículo), nunca um ícone de foto quebrada. O estilo "wire" denso
  original (`_linha_noticia`/`_renderizar_lista`) continua **intocado**
  — usado só por TOP MERCADO e pelo bloco compacto da aba EQUITY.
- **Foto da matéria sem nenhuma requisição de rede extra**: a imagem
  (meta `og:image`) é extraída do MESMO download HTML já usado pra
  gerar o resumo (`trafilatura.extract(..., with_metadata=True)`) — zero
  fonte nova, zero custo extra. Fica cacheada junto do resumo no Supabase
  (`resultado.imagem`, mesma tabela `resumos_ia_cache`).
- **Morning Call intercalado cronologicamente no feed**, não mais numa
  seção isolada: itens "LIVE" da Genial (Morning Call, Resumo da Manhã,
  Fechamento de Mercado etc — já coletados pelo RESEARCH, ver
  `data/research/genial_lives.py`) ganham um card próprio
  (`_cartao_live`), identificado por programa+casa, posicionado por
  horário real entre as notícias. Nova coluna `publicado_em` (timestamp
  completo) em `research_itens` — nullable, preenchida só pelas lives;
  sem ela (banco ainda não migrado), o item aparece sem hora exibida
  (nunca inventada) e `salvar_itens` cai pro upsert antigo sem quebrar a
  coleta de nenhuma outra casa. **Ação necessária**: rodar
  `sql/research.sql` atualizado no Supabase (idempotente).
- **Resumo do Morning Call reescrito** (`data/research/resumir.py`,
  foco `MORNING_CALL`, mesmo sistema de IA/cache de sempre — nenhum
  pipeline novo): troca o resumo genérico por estrutura real **O QUE
  IMPORTA HOJE** (Brasil/Exterior/Juros/Câmbio/Commodities/Ações, só os
  temas que o episódio de fato cobriu) + **DESTAQUES** (tickers citados
  pelo nome), reforçando a separação FATO vs VISÃO DA CASA/ANALISTA vs
  LEITURA e proibindo explicitamente inventar tese/impacto/consenso/
  preço-alvo/recomendação. Cai pro formato narrativo genérico quando o
  episódio não tem conteúdo real pros blocos (nunca força template vazio).
- **Integração NEWS↔RESEARCH no dialog da notícia**: quando um ticker do
  item já tem recomendação/preço-alvo coletado da Genial, aparece um
  bloco compacto "Research" dentro do card de detalhe — mesma função
  cacheada que a aba RESEARCH já usa (`obter_recomendacoes`), zero fonte
  nova, zero chamada de IA, nunca N+1 (só no dialog já aberto).
- **Testes** (`tests/test_news_fase3.py` novo — 26 checks; +9 em
  `tests/test_ia_cache.py`; `tests/test_research_fase3.py` novo — 17
  checks): extração de imagem do mesmo download (sucesso, sem og:image,
  JSON malformado, falha de fetch, link não resolvido), `obter_varios`/
  `obter_resumos_prontos` em lote (1 única query, nunca N+1), merge
  cronológico NOTÍCIA+LIVE (pego um bug real de ordenação por string
  entre offsets de fuso diferentes — corrigido comparando datetime de
  verdade), hora de exibição honesta (nunca inventa HH:MM sem
  `publicado_em`), teasers (news e live), `publicado_em` aditivo/
  gracioso no upsert (incluindo coluna ausente no banco), prompt do
  Morning Call. `compileall` do projeto limpo. Validação de nível
  Streamlit via harness `AppTest` isolado (scratchpad, fora do repo,
  mesmo padrão de fases anteriores — nunca toca `auth.py`/login real):
  feed completo (foto ok, foto ausente, Morning Call intercalado,
  Morning Call sem resumo), clique abrindo o dialog (resumo + contexto
  RESEARCH), falha total de fontes, watchlist vazia — todos sem exceção;
  + harness separado confirmando TOP MERCADO e o bloco compacto da
  EQUITY (estilo wire, intocado) continuam funcionando, inclusive o
  dialog com a seção nova de contexto RESEARCH.
- **Limitação real**: validação visual (como o card realmente fica na
  tela — cor, espaçamento, densidade) não foi feita num navegador de
  verdade neste ambiente (sandbox de nuvem sem Playwright/Chromium
  configurado pro app completo) — só os harnesses `AppTest` acima
  (corretude de render/estado do Streamlit, não aparência). Pendência
  real: Rodrigo confirmar visualmente em `pregao.streamlit.app`.
- Arquivos: `ui/news_tab.py`, `data/news.py`, `data/ia_cache.py`,
  `data/research/resumir.py`, `data/research/genial_lives.py`,
  `data/research/store.py`, `sql/research.sql` + 3 arquivos de teste
  novos/estendidos. Nenhuma mudança em CALENDÁRIO/CVM/MACRO/MERCADO/
  preços/Supabase (arquitetura)/sistema de cache existente (só reuso).

## 2026-10-02 (feat: CALENDÁRIO - Hub do evento)

- Detalhe de um evento vira um hub compacto: RESEARCH, NEWS, CVM e
  HISTÓRICO (resultados já entregues pelo ticker), nessa ordem. Seção
  some quando vazia. Todo link abre a fonte original em nova aba.
- `obter_documentos_cvm` agora é chamado 1x por `_detalhe_evento` e
  reaproveitado por CVM e HISTÓRICO (evita N+1). Zero fonte nova, zero
  chamada de IA, `data/eventos.py` intocado.
- +17 testes novos (`tests/test_calendario_ui.py`, 29 no total).

## 2026-10-02 (fix: CALENDÁRIO V3 - separa PRÓXIMOS RESULTADOS de PRAZOS CVM)

- PRAZO CVM ≠ data de divulgação. A UI agora separa visualmente em duas
  listas: "PRÓXIMOS RESULTADOS" (só CONFIRMADO/ESTIMADO, "Nenhuma data
  de divulgação confirmada." quando vazio) e "PRAZOS CVM" (ticker, data,
  período, status). Painel renomeado de "PRÓXIMOS RESULTADOS DA
  WATCHLIST" pra "RESULTADOS DA WATCHLIST".
- Detalhe de um evento PRAZO CVM agora mostra aviso explícito: "Prazo
  regulatório para entrega do documento. Não representa necessariamente
  a data de divulgação do resultado."
- Painel principal renomeado de "CALENDÁRIO DE RESULTADOS" pra
  "CALENDÁRIO"; mensagem de período vazio ajustada pra "Nenhum evento
  no período."
- Nenhuma mudança em `data/eventos.py` (lógica/fonte dos eventos
  intocada) - só semântica da UI. 12 testes novos
  (`tests/test_calendario_ui.py`).

## 2026-10-01 (feat: CALENDÁRIO V2 - prioridade/dedup/cache resiliente)

- **Investigação real**: dados ao vivo da CVM confirmam que a categoria
  "Calendário de Eventos Corporativos" não tem a data do evento em
  nenhum campo estruturado (só data de protocolo) - a data real só
  existe dentro do PDF, exatamente o "texto ambíguo" que não deve virar
  CONFIRMADO. Sem fonte oficial segura identificada, o pipeline real
  continua só com PRAZO_CVM - decisão deliberada, documentada.
- Nova camada, testada com dados sintéticos (pronta pra quando uma fonte
  real existir): `mesclar_eventos` (CONFIRMADO > ESTIMADO > PRAZO_CVM
  pro mesmo ticker+período, nunca duplicado, fonte perdedora nunca
  escondida) e `aplicar_cache_resiliente` (nunca regride um
  CONFIRMADO/ESTIMADO conhecido de volta pra PRAZO_CVM só porque a
  fonte falhou numa consulta pontual).
- Watchlist agora ordena por confiabilidade, não só por data. Detalhe
  do evento mostra fonte como link e aviso quando o dado pode estar
  desatualizado.
- +12 testes novos (33 no total em `tests/test_eventos.py`).

## 2026-10-01 (feat: nova aba CALENDÁRIO de resultados corporativos)

- Nova aba CALENDÁRIO (v1): agenda de resultados (ITR/DFP) agrupada por
  data, com destaque "PRÓXIMOS RESULTADOS DA WATCHLIST" e filtros
  [MINHA WATCHLIST/TODOS/SETOR] × [SEMANA/MÊS].
- Única fonte de data real disponível hoje: prazo regulatório da CVM
  (Instrução 480/2009 - ITR 45 dias, DFP ~3 meses) - todo evento vem
  como status PRAZO_CVM; CONFIRMADO/ESTIMADO já estão na estrutura,
  prontos pra quando houver fonte confiável. Cruza com documentos CVM
  já publicados pra não mostrar como pendente um trimestre já entregue.
- Detalhe de cada evento mostra contexto de CVM/NEWS/RESEARCH **só se
  já existir no sistema** - zero chamada de IA.
- Bug real corrigido durante o desenvolvimento: cálculo pulava o
  trimestre recém-encerrado (ainda dentro do prazo) direto pro seguinte.
- `tests/test_eventos.py` (novo, 21 checks) + validação visual via
  Playwright.

## 2026-10-01 (feat: Research - contexto de NEWS por ativo)

- Research de um ticker ganha seção "CONTEXTO RECENTE · NEWS" (até 5
  notícias, mais recentes primeiro, só título+data+link) - reaproveita
  `data.news.obter_noticias` (mesma função/cache/identificador que a
  aba NEWS já usa, nenhum sistema novo). Nunca gera resumo de IA, nunca
  afirma causalidade.
- Só é chamado quando um resumo é de fato exibido (não na lista inteira)
  - sem N+1, sem deixar o Research mais lento.
- 11 testes novos (`tests/test_research_news_context.py`) + validação
  visual via Playwright.

## 2026-10-01 (fix: Research - fallback de modelo quando cota da IA esgota)

- **Causa**: `_chamar_groq` falhava (HTTP 429, free tier Groq) e o
  resumo ficava direto indisponível, sem segunda tentativa. 2 pontos na
  UI também vazavam texto cru de exceção pra falhas não-cota (achado
  junto, corrigido).
- **Fallback sem credencial nova**: mesma conta/chave Groq, segundo
  modelo (`openai/gpt-oss-120b`) - cota/rate-limit na Groq é por modelo,
  não por conta. Testado manualmente antes de habilitar.
  `_chamar_groq_com_fallback` tenta 1x o principal, 1x o fallback se
  necessário (nunca loop), nunca expõe detalhe técnico na UI (só no log
  via `_log_erro_ia`).
- Cache (resumo já salvo nunca chama IA de novo) e separação entre erro
  de extração de texto vs erro de IA - confirmados intactos, sem
  mudança necessária.
- 7 cenários novos de teste (modelo principal, fallback por cota,
  fallback por erro técnico, ambos falhando, skip de modelo já sabido
  esgotado, cache, separação de motivos).

## 2026-10-01 (test: Research - primeira suíte de testes commitada)

- `tests/test_research.py` (novo diretório `tests/`, primeiro arquivo de
  teste do projeto a ser commitado) - 19 checks determinísticos
  (histórico de mudanças + parsing da extração estruturada), Groq e
  Supabase mockados, roda sem secrets nem custo de API.
- Validação visual da aba RESEARCH via Playwright (harness isolado) -
  "O QUE MUDOU" e Research Radar renderizando corretamente, sem erro de
  console.

## 2026-10-01 (feat: Research - separação FATO/visão da casa no prompt)

- Prompt narrativo ganha uma regra nova (não substitui nada): opinião/
  expectativa de casa/analista precisa continuar atribuída
  explicitamente dentro do texto ("Segundo a X...") - nunca vira fato de
  mercado. Leitura própria do sistema (quando conecta pontos que a fonte
  não conecta) também precisa vir sinalizada como tal. Foco de Morning
  Call reforçado pra sempre nomear quem falou e quais ativos foram
  citados. Validado com chamadas reais à Groq.

## 2026-10-01 (feat: Research - "O que mudou" + Research Radar)

- Novo painel "O QUE MUDOU" na watchlist do RESEARCH - só aparece quando
  há mudança real de recomendação/preço-alvo (sempre citando a casa,
  nunca "consenso de mercado"). Novo painel **Research Radar** (CASA |
  TICKER | TIPO | DATA | STATUS) com sinais reais (NOVO = relatório
  publicado hoje; MUDANÇA DE TARGET/RECOMENDAÇÃO = histórico comparado).
- `coletor_local.py` agora também coleta snapshot de recomendações da
  Genial (necessário pra popular o histórico em produção - mesma
  limitação de WAF que já afetava a coleta de relatórios).

## 2026-10-01 (feat: Research - extração estruturada + histórico não-perecível)

- `resumir_com_groq` agora também extrai preço-alvo/recomendação (só
  documentos tipo AÇÕES, chamada extra pequena reaproveitando o texto
  já carregado) - regra explícita: nunca estimar, só reportar o que
  estiver literalmente no texto. Prompt narrativo principal **intocado**.
- 2 colunas novas em `research_itens` (`preco_alvo`, `recomendacao`) e
  nova tabela `research_recomendacoes_historico` (não-perecível, ao
  contrário de `research_itens` que apaga após 5 dias) - base real pra
  "O que mudou" em partes futuras desta fase.
- **Ação necessária**: rodar `sql/research.sql` atualizado no Supabase
  (idempotente, seguro re-rodar).
- Testado com 9 cenários reais via Groq (preço-alvo/recomendação certos
  quando existem, `None` quando não existem - nunca inventado) + 12
  testes de histórico com Supabase mockado.

## 2026-10-01 (perf: corrige scroll pulando pro topo ao filtrar)

- **RESEARCH, CVM e TOP MERCADO**: clicar num filtro (pill de ticker/
  tipo/casa/região/setor, busca, paginação) disparava rerun da página
  inteira, resetando a posição de scroll. Corrigido com `@st.fragment`
  nas 3 funções de entrada (`render_research`, `render_cvm`,
  `render_top_mercado`) - mesmo padrão já usado em NEWS. Zero mudança
  de dado/lógica.

## 2026-10-01 (feat: workspace modular em VISÃO GERAL + MACRO)

- **VISÃO GERAL e MACRO ganham layout livre** (drag/resize), mesma
  mecânica já validada em produção na aba MERCADO. VISÃO GERAL já
  estava estruturada em funções de painel discretas - só precisou
  registrar (`REGISTRO_PAINEIS`) e trocar o renderizador, zero
  reescrita de conteúdo. Adicionados controles de ordem/visibilidade no
  CONFIG pra VISÃO GERAL (faltavam - sem eles, um painel oculto lá
  ficaria preso sem jeito de reexibir).
- `ui/workspace.py` continua sem nenhum caso especial por aba
  (`aba_id` é só uma string) - mesma correção de 3 bugs reais já
  aplicada vale pra todas as abas que adotam o sistema.

## 2026-10-01 (feat: ticker de mercado unificado)

- **Duas faixas de ticker viram uma só.** A faixa de índices (IBOVESPA/
  DÓLAR/EURO, animação contínua em CSS puro) e a faixa da watchlist
  pessoal (estática, cortava com `overflow-x:auto`, posicionada logo
  após a NAV) se fundem numa única fita dentro do header fixo - a
  watchlist entra na mesma lista de itens que já alimentava o loop dos
  índices, mesma fonte de dados (`obter_cotacao`, já em uso), zero
  ticker inventado.
- `_watchlist_chips()` e seu CSS (`.wchip*`) removidos - deixaram de
  existir como faixa separada.
- Validado com Playwright (harness com CSS/DOM reais, sem login): 1
  faixa só, animação de movimento confirmada em tempo real, geometria
  HEADER→TICKER→NAV→CONTEÚDO sem sobreposição, zero erro de JS.

## 2026-10-01 (fix: workspace modular - 3 bugs reais corrigidos, validado em producao)

- **Drag/resize do workspace modular (MERCADO) não funcionava de verdade
  em produção** (feature abaixo tinha ido ao ar quebrada). 3 causas
  independentes em `ui/workspace.py`: (1) conflito de especificidade CSS
  fazia `position:absolute` nunca ser aplicado nos painéis; (2) a ponte
  JS→Python só disparava `input`, que o `st.text_input` do Streamlit não
  comita pro backend (precisa de blur/Enter) - nada era persistido; (3)
  a flag anti-duplicação de listener (`dataset.workspaceLigado`)
  sobrevivia entre reruns num elemento preservado pelo React, enquanto o
  Streamlit recria o iframe do script a cada rerun - só o primeiro gesto
  da sessão funcionava. Detalhes completos (causa, por que quebrava,
  correção) no PROGRESSO.md.
- Achados e corrigidos só com um harness Playwright dedicado (mouse real
  no DOM) - AppTest não executa JS/interação de navegador, por isso
  nenhum desses 3 bugs tinha aparecido nos testes anteriores.
- **Confirmado por Rodrigo rodando de verdade em pregao.streamlit.app.**
- Commit `bf023c2`. Único arquivo alterado: `ui/workspace.py`.

## 2026-10-01 (feature: workspace modular/layout livre em MERCADO)

- **MERCADO ganha layout livre** (`ui/workspace.py`, novo): arraste pelo
  título do painel pra mover, pela borda/canto inferior-direito pra
  redimensionar — sem lib de grid de terceiro (CSS posiciona os mesmos
  `st.container` de sempre; JS via `st.iframe` manipula o DOM real do
  app, mesma origem; resultado final volta pro Python por um
  `st.text_input` oculto, só ao soltar o mouse). Popover "⚙" por painel
  (restaurar tamanho/posição, ocultar) e botão pra restaurar a aba
  inteira. Nova prefs `layout_paineis_livre`. MERCADO é a aba piloto;
  as demais continuam no sistema antigo de tamanhos fixos.
- **Corrigido antes de ir pro ar**: o script usava
  `st.components.v1.html` (API deprecada desde 01/06/2026); trocado por
  `st.iframe`, que por sua vez rejeita `height=0` — ajustado pra
  `height=1`.
- Detalhes completos (arquitetura, decisões de unidade x/y/w/h, testes)
  no PROGRESSO.md.

## 2026-09-28 (feature: transcrição das lives da Genial)

- **`data/research/genial_lives.py` passa a coletar de verdade**: pedido
  explícito do Rodrigo. O mecanismo (feed RSS do canal no YouTube +
  legenda automática via `youtube_transcript_api`) já estava pronto e
  testado há dias, mas ficava desligado porque o robots.txt do YouTube
  proíbe `/feeds/videos.xml` pra bots genéricos — mesma política de
  respeitar robots.txt usada em toda coleta do projeto. Removida a
  checagem de robots.txt SÓ nesse módulo, com justificativa documentada
  no próprio arquivo (uso pessoal/não-comercial, volume baixo,
  exceção única — não generalizar sem decisão explícita igual).
- `CASAS["genial_lives"]` (`data/research/__init__.py`):
  `disponivel`/`ativa_por_padrao` viram `True`.
  `config.PREFS_PADRAO["research_casas_ativas"]` ganha "genial_lives"
  pra usuário novo. **Usuário existente (Rodrigo) precisa marcar
  manualmente** "Genial (Lives)" em CONFIG → CASAS DE RESEARCH (prefs
  já salvas não migram sozinhas, mesma limitação que já existia pra
  esse seletor).
- Testado com chamada real: feed retornou 9 vídeos (Morning Call,
  Fechamento de Mercado, Podcast Genial Analisa), transcrição extraída
  com sucesso de um deles (35.994 caracteres). AppTest na aba RESEARCH
  sem exceção.

## 2026-09-28 (feature: composição oficial do Ibovespa via B3)

- **Universo de tickers da aba MERCADO (e da busca global) deixa de ser
  uma lista curada à mão e passa a vir da API oficial e pública da B3**
  (`data/ibovespa.py`, novo — mesmo endpoint usado pelo site oficial de
  composição do índice, sem autenticação). Retorna a carteira teórica
  real do Ibovespa (76 papéis hoje, contra ~64 aproximados antes) com
  peso de cada papel; cache de 24h (a carteira só muda em rebalanceamento
  trimestral). Descoberto e confirmado funcionando neste sandbox — item
  novo no DIAGNÓSTICO DE FONTES ("B3 (composição Ibovespa)") pra
  confirmar também em produção.
- **`config.IBOVESPA_COMPOSICAO` renomeado pra `IBOVESPA_SETORES`**: a B3
  não classifica por setor econômico nesse endpoint, então a curadoria
  manual continua existindo, mas só como mapa ticker→setor (+ fallback
  de universo de tickers se a B3 falhar). Ticker real sem setor curado
  cai em "Outros" em vez de inventar classificação.
- **24 papéis novos que a composição oficial trouxe e não estavam na
  lista antiga ganharam setor curado** (ex: ALOS3→Shoppings e Imóveis,
  ITSA4/BBDC3→Bancos, BBSE3/PSSA3/CXSE3→Seguros [categoria nova],
  COGN3/YDUQ3→Educação [categoria nova], VBBR3→Petróleo e Gás,
  TAEE11/EGIE3/ENGI11/ISAE4→Energia Elétrica, CSMG3→Saneamento, entre
  outros) — sem isso, ~1/3 dos papéis reais apareceria sem setor no
  painel SETORIAL.
- **JBSS32 confirmado fora do índice oficial** (não é mais membro do
  Ibovespa desde a migração pra BDR/NYSE) — continua funcionando
  normalmente na busca/watchlist (não depende de estar no índice), só
  não entra mais nos painéis de visão de mercado (termômetro, altas/
  baixas, setorial), que são especificamente sobre o índice.
- Testado via `streamlit.testing.v1.AppTest` (VISÃO GERAL, MERCADO,
  EQUITY, sem exceção) e chamada real contra a B3 (76/76 papéis com
  dado válido, 0 em "Outros" depois da curadoria). `compileall` limpo.

## 2026-09-28 (bug real + pedido: tickers desatualizados + desempenho semana/mês)

- **Bug real relatado pelo Rodrigo**: buscou "JBSS3" na busca global e o
  ticker não foi reconhecido nem adicionado à watchlist. Investigado a
  fundo (não presumido): confirmado via yfinance + pesquisa que **13
  tickers da lista curada (`config.IBOVESPA_COMPOSICAO`) estavam
  desatualizados** por eventos corporativos reais entre 2025 e 2026 —
  fusões, mudanças de nome/ticker e uma deslistagem:
  - ELET3/ELET6 → **AXIA3** (Eletrobras virou Axia Energia, nov/2025)
  - EMBR3 → **EMBJ3** (Embraer, nov/2025)
  - JBSS3 → **JBSS32** (JBS migrou pra NYSE, ação local virou BDR)
  - MRFG3 + BRFS3 → **MBRF3** (fusão Marfrig+BRF, set/2025)
  - NTCO3 → **NATU3** (Natura&Co incorporada pela Natura Cosméticos)
  - CCRO3 → **MOTV3** (CCR virou Motiva, mai/2025)
  - RRRP3 → **BRAV3** (fusão 3R+Enauta, virou Brava Energia)
  - ARZZ3 → **AZZA3** (fusão Arezzo+Grupo Soma, virou Azzas 2154)
  - CPLE6 → **CPLE3** (mesma empresa, classe de ação diferente — CPLE6
    parou de responder no yfinance)
  - AZUL4 e CRFB3: **removidos sem substituto** (AZUL4 virou AZUL54, que
    também não responde no yfinance; CRFB3/Carrefour Brasil foi
    deslistada de verdade em 30/05/2025, fechou capital).
  - Todos os 12 tickers novos testados individualmente contra dado real
    antes de entrar no config — confirmado 60/60 papéis da lista
    curada com dado válido agora (antes: 47/60, 13 falhando).
- **Pedido do Rodrigo**: desempenho da semana e do mês, além do dia, em
  VISÃO GERAL e MERCADO. Adicionado seletor DIA/SEMANA/MÊS (efeito
  imediato) nos painéis Maiores Altas/Baixas, Termômetro e Desempenho
  Setorial — VISÃO GERAL reusa essas mesmas funções, ganha o recurso de
  graça. Cada painel tem sua janela independente (mudar um não afeta os
  outros). Janelas: 7/30 dias corridos, mesma convenção já usada nos
  retornos da aba EQUITY (1S/1M).
- Arquivos: `config.py` (tickers corrigidos), `data/news_setores.py`
  (mesmos tickers no classificador de setor do TOP MERCADO/NEWS),
  `data/mercado.py` (`variacao_semana_pct`/`variacao_mes_pct`, período
  do lote 5d→2mo), `ui/mercado_tab.py` (seletor de janela).
- Testes: `compileall` limpo; `obter_panorama_ibovespa()` confirmado
  60/60 com dado válido (era 47/60); teste dirigido do seletor de
  janela (mudança de conteúdo ao trocar DIA→SEMANA→MÊS, painéis
  independentes entre si); AppTest nas 9 seções sem exceção.

## 2026-09-28 (ETAPA 8 — busca global no header)

- **Busca global (nova)**: campo de busca acima da navegação principal,
  visível em qualquer aba — busca por ticker ou nome (mesmo autocomplete
  da ETAPA 1). Três atalhos: **EQUITY ↗** (abre a cotação completa do
  ativo), **NOTÍCIAS ↗** (abre NEWS já filtrado por esse ticker), **+
  WATCHLIST** (só adiciona, sem sair da aba atual).
- **Auto-adiciona à watchlist quando necessário**: EQUITY e NEWS só
  mostram dado de tickers da watchlist (é assim que já funcionavam) —
  os atalhos "↗" adicionam o ticker primeiro (com a mesma validação já
  usada na barra lateral) se ele ainda não estiver lá.
- **Bug real pego no teste**: `st.session_state["secao_ativa"]` (a key
  do próprio widget de navegação) só pode ser escrita ANTES desse
  widget instanciar no mesmo rerun — escrever depois derruba com
  `StreamlitWidgetAlreadyInstantiatedError`. Corrigido reordenando o
  código: o cálculo das seções e a busca global agora vêm ANTES do
  widget de navegação em si (puro reposicionamento, lógica do nav
  intocada).
- Arquivos: `app.py`.
- Testes: `compileall` limpo; teste dirigido (usuário novo por
  execução) cobrindo os 3 atalhos com tickers reais fora da watchlist
  (MELI34 → EQUITY, BBAS3 → NOTÍCIAS com filtro pré-aplicado, AAPL34 →
  só adicionar sem navegar); AppTest nas 9 seções sem exceção.

## 2026-09-26 (revisão da ETAPA 7 — tamanho do painel direto na aba)

- **Feedback do Rodrigo**: a primeira versão da ETAPA 7 só deixava
  escolher tamanho/visibilidade dentro do formulário de CONFIG, longe
  do painel — sem ver o resultado na hora. Pedido explícito: "queria
  escolher na aba mesmo".
- **Popover "⚙" em cada painel** (MACRO/MERCADO): tamanho (1/4, 1/2,
  3/4, FULL) muda com efeito imediato, sem formulário — clica, o painel
  já muda de largura na hora. Também dá pra esconder o painel direto
  dali. Persiste de verdade (Supabase), não só na sessão.
- **CONFIG agora só cuida de reexibir** um painel escondido (única coisa
  que precisa vir de fora — um painel escondido não tem cabeçalho pra
  clicar). Tamanho saiu do formulário de CONFIG de propósito, pra não
  ter duas UIs fazendo a mesma coisa.
- Arquivos: `ui/paineis.py` (popover novo, `controle_layout_config` →
  `controle_visibilidade_config`, sem tamanho), `ui/macro_tab.py`/
  `ui/mercado_tab.py` (`persistir_fn` repassado), `app.py` (integração).
- Testes: `compileall` limpo; teste dirigido com usuário novo por
  execução (evita contaminar com estado de testes antigos — achado
  real do próprio processo de teste, não da aplicação): resize
  imediato persistindo sem CONFIG, esconder painel direto na aba,
  reexibir via CONFIG; AppTest nas 9 seções sem exceção.

## 2026-09-25 (correção urgente — KeyError em produção na aba EQUITY)

- **Bug real relatado pelo Rodrigo em produção**: `KeyError: 'roe'` ao
  abrir EQUITY, traceback apontando pra tabela FUNDAMENTOS (ETAPA 4).
- **Causa raiz**: `data/prices.py:obter_indicadores()` usa
  `_ultimo_indicadores_valido()` (`st.cache_resource`, sobrevive entre
  deploys no mesmo processo do Streamlit Cloud) como fallback quando a
  coleta do momento falha. Um valor cacheado ANTES da ETAPA 4 (sem
  `roe`/`margem_*`/`divida_liquida`, campos adicionados só depois)
  ficava vivo na memória do processo; quando esse fallback era usado, o
  dict retornado não tinha as chaves novas — `ind['roe']` em `app.py`
  quebrava com `KeyError`.
- **Correção**: a mesclagem do fallback agora começa do schema ATUAL
  (`resultado`, todas as chaves de hoje presentes) e só sobrescreve com
  o que `anterior` realmente tiver — garante todas as chaves sempre
  presentes, mesmo com um cache mais antigo. Reproduzido com um cache
  falso no formato antigo antes de corrigir, confirmado que o bug some
  depois.
- Arquivos: `data/prices.py` (`obter_indicadores`).
- Testes: `compileall` limpo; reprodução direta do bug (cache simulado
  no formato pré-ETAPA-4) confirmando `KeyError` ANTES da correção e
  ausência dele DEPOIS, com os valores antigos preservados e os campos
  novos virando `None` (não quebra, não inventa dado); `obter_indicadores`
  com dado real (PETR4) continua retornando todos os campos certos;
  AppTest nas 9 seções sem exceção.

## 2026-09-25 (ETAPA 7 — layout configurável: visibilidade + tamanho de painel)

- **Visibilidade e tamanho por painel (MACRO e MERCADO)**: além de
  reordenar (já existia), agora dá pra esconder um painel e escolher a
  largura dele (1/4, 1/2, 3/4, FULL) em CONFIG. Painéis na mesma linha
  com largura somando até 1.0 ficam lado a lado (`st.columns`); um
  painel FULL sempre fica sozinho na própria linha.
- **Sem redimensionamento livre com o mouse**: decisão já registrada
  antes (FILA2-T5) e mantida — Streamlit não tem drag-resize nativo, e
  introduzir um componente de terceiros seria uma dependência nova. As
  4 larguras fixas cobrem o pedido comum ("quero X e Y lado a lado,
  menores") só com `st.columns()`.
- **Escopo**: só MACRO e MERCADO, as únicas abas que já usavam o sistema
  de painéis registrados (`ui/paineis.py`). Migrar EQUITY/CVM/NEWS/
  RESEARCH/TOP MERCADO/VISÃO GERAL pra esse sistema é um trabalho bem
  maior (redesenhar cada painel pra funcionar numa coluna mais estreita)
  — fora do escopo desta rodada.
- **Zero mudança de comportamento pra quem nunca configurar nada**: sem
  config salva, cada painel continua FULL width, um por linha, exatamente
  como antes (`st.container(border=True)` direto, sem `st.columns`
  desnecessário).
- Arquivos: `ui/paineis.py` (`controle_layout_config`, empacotamento em
  linhas), `config.py` (`paineis_visiveis`/`tamanho_paineis` em
  `PREFS_PADRAO`), `app.py` (integração no formulário de CONFIG).
- Testes: `compileall` limpo; testes unitários do empacotamento em
  linhas e da resolução de tamanho/visibilidade (com e sem config
  salva); teste dirigido end-to-end (AppTest) esconder um painel +
  redimensionar outro via CONFIG, salvar, reabrir MACRO e confirmar que
  renderiza sem exceção com o layout novo; AppTest nas 9 seções sem
  exceção.

## 2026-09-25 (ETAPA 6 — RESEARCH: filtros consistentes com o resto do app)

- **Filtros de Casa/Tipo/Ticker (aba RESEARCH)** trocados de
  `st.multiselect`/`st.selectbox` (chips genéricos do Streamlit) para
  `st.pills` (mesmo componente visual usado em CVM/NEWS/TOP MERCADO/
  MERCADO) — Casa e Tipo em modo multi-seleção (mesmo comportamento de
  antes, tudo selecionado por padrão), Ticker em seleção única com
  "Todos". Zero mudança na lógica de filtro em si (mesma comparação
  `in`/`==` sobre as mesmas listas) — só o widget mudou.
- Adicionado `flex-wrap` nos grupos de pills da aba (mesma regra já
  usada em NEWS/CVM) — sem isso, Tipo (até 6 opções) podia estourar a
  largura de uma coluna de 1/3.
- Auditoria do resto da aba (feed de relatórios, painel watchlist,
  cabeçalho): sem achados adicionais — já bem polido de sessões
  anteriores, nenhuma mudança fora dos filtros.
- Arquivos: `ui/research_tab.py`.
- Testes: `compileall` limpo; teste dirigido com dados mockados (Genial/
  XP bloqueadas neste sandbox, não dá pra testar com dado real de
  research aqui) confirmando as pills vêm com tudo selecionado por
  padrão e o filtro por casa/ticker funciona (3→2→1 relatórios); AppTest
  nas 9 seções sem exceção.

## 2026-09-25 (ETAPA 5 — CVM: bloco de destaques)

- **Painel DESTAQUES (novo)** no topo da aba CVM, antes da busca/filtros:
  fatos relevantes nos últimos 30 dias, ticker mais ativo (mais
  documentos no período) e último documento recebido — pulso rápido da
  atividade da watchlist antes de filtrar/buscar. Calculado sobre TODOS
  os documentos (não filtrados), em memória, sem consulta nova à CVM.
- Fecha o item pendente da ETAPA 5 do redesign ("filtros mais
  granulares, bloco de destaques") — os filtros/busca já tinham sido
  cobertos no upgrade anterior da aba CVM.
- Arquivos: `ui/cvm_tab.py` (`_painel_destaques`, `_dentro_de_dias`).
- Testes: `compileall` limpo; teste dirigido confirmando os 3 campos
  com valor real (1 fato relevante, PETR4 como mais ativo com 6
  documentos, último documento 19/09/2026); reteste completo da CVM
  (filtro/busca/paginação/reset/abertura de documento) sem regressão;
  AppTest nas 9 seções sem exceção.

## 2026-09-25 (upgrade tela inicial/login — pedido explícito)

- **Tela de apresentação (sem login) redesenhada** de ponta a ponta:
  título forte ("SEU TERMINAL DE MERCADO." com cursor piscando), subtítulo
  e microcopy curtos (substituem o parágrafo longo anterior), linha de
  tags (B3 · MACRO · JUROS · NEWS · RESEARCH · CVM), prévia ilustrativa
  do terminal (IBOVESPA/DÓLAR + mini watchlist + notícias mock,
  claramente rotulada "PRÉVIA ILUSTRATIVA" — não são dados reais) e botão
  "ENTRAR COM GOOGLE" com ícone oficial do Google (SVG embutido, sem
  request externo) e hover discreto.
- **Zero mudança em autenticação**: `st.login()`/`st.user`/sessão/rotas
  intocados — só a apresentação (`auth.tela_apresentacao()`) mudou.
- **Decisão**: prévia do terminal usa dados estáticos/ilustrativos, não
  busca cotação real — evita adicionar chamada de rede numa tela que
  qualquer visitante anônimo carrega (antes de qualquer login/cache por
  usuário), e o rótulo "PRÉVIA ILUSTRATIVA" deixa claro que não é dado ao
  vivo (consistente com o princípio do projeto de nunca fazer dado
  passar por real quando não é).
- Arquivos: `auth.py` (reescrito).
- Testes: `compileall` limpo; AppTest da tela sem login (sem mock de
  autenticação — testa o caminho real de visitante anônimo) confirma
  render sem exceção e todos os elementos (hero/tags/prévia/botão)
  presentes no HTML; AppTest nas 9 seções autenticadas sem exceção
  (confirma que nada fora da tela de login quebrou). **Validação visual
  em navegador não foi possível** (extensão Chrome não conectou nesta
  sessão, confirmado pelo Rodrigo) — commitado sem essa confirmação, a
  pedido dele; fica pendente conferir visualmente (hero/prévia/botão/
  responsividade) na próxima vez que abrir o app.

## 2026-09-25 (upgrade aba CVM — pedido explícito, fora da ordem do redesign)

- **Bug real de raiz corrigido:** a tabela da aba CVM usava
  `st.columns([88, 62, 118, 1])` pra DATA/TICKER/TIPO/ASSUNTO — esses
  números são pesos RELATIVOS (não pixels), então a coluna de assunto
  recebia 1/269 da largura (~0,4%), não "o resto da tela" como o
  comentário antigo sugeria. Era a causa raiz do conteúdo cortado à
  direita, não a truncagem em si. Corrigido pra `[9, 8, 16, 55]`
  (assunto ~62% da largura) + cabeçalho de coluna novo (a tabela não
  tinha nenhum antes).
- **Busca textual (nova):** campo "Buscar documentos..." acima dos
  filtros, procura em ticker/assunto/tipo/categoria original
  (normalizado, sem acento/maiúscula), combinável com os filtros de
  ticker/tipo já existentes — tudo em memória sobre os documentos já
  coletados, nenhuma consulta nova à CVM.
- **Paginação real (nova):** substituiu o "VER MAIS" incremental por
  navegação por página (‹ Anterior / números / Próxima ›), 50 documentos
  por página, reseta pra página 1 quando filtro/busca muda. Removida a
  janela automática de 30 dias (a ordenação por data mais recente
  primeiro já resolve isso naturalmente com paginação de verdade).
- **Hover de linha + badges mais compactos:** cada linha agora é um
  `st.container(key=...)` de verdade (antes as colunas eram soltas),
  permitindo highlight de fundo ao passar o mouse; badges de tipo com
  padding/alinhamento mais consistentes.
- **Contador reformatado:** "N resultados · M documentos" quando há
  filtro ativo, só "M documentos" quando não há.
- **Descrição da aba compactada:** de um parágrafo longo pra duas linhas
  curtas (principal + secundária).
- Arquivos: `ui/cvm_tab.py` (reescrito). `data/cvm.py` não mudou — a
  pipeline coleta→cache→filtro já era 100% em memória, sem nova consulta
  por filtro (confirmado antes de mexer, não precisou de mudança).
- Testes: `compileall` limpo; AppTest em todas as 9 seções sem exceção;
  teste dirigido da CVM cobrindo carga inicial (653 docs reais),
  filtro ticker (PETR4: 271), filtro ticker+tipo (37), busca combinada
  com os dois filtros (8), reset pra TODOS (volta a 653, página volta a
  1), paginação (avança pra página 2), e abertura de documento (dialog
  abre) — todos passando contra dado real. **Validação visual em
  navegador pendente**: a extensão Chrome não conectou nesta sessão,
  então não deu pra confirmar visualmente (layout/cores/responsividade)
  antes do commit, a pedido do Rodrigo. Fica pendente conferir na
  prática.

## 2026-09-25 (redesign — ETAPA 4: EQUITY)

- **Painel FUNDAMENTOS (novo, dentro de INDICADORES):** ROE, margem
  líquida, margem operacional, margem EBITDA e dívida líquida (com
  múltiplo DL/EBITDA) — tudo via `tk.info` do yfinance, mesmo mecanismo
  de fallback/cache já usado pelos indicadores existentes.
- **ROIC ficou de fora:** testado contra dado real (PETR4/VALE3/ITUB4/
  MELI34) e o `tk.info` não tem campo equivalente — calcular na mão
  exigiria estimar capital investido e taxa efetiva de imposto a partir
  de outros relatórios, virando aproximação em vez de dado reportado.
  Mesmo princípio de nunca inventar dado já aplicado no resto do
  projeto.
- **Bug real pego no teste:** `ebitdaMargins`/margens baseadas em custo
  de produtos vendidos vêm `0.0` (não `None`) do yfinance pra bancos
  (ITUB4) — não é margem zero de verdade, é ausência de dado pro modelo
  contábil de instituição financeira (sem EBITDA/COGS tradicional).
  Mostrar "0,00%" seria enganoso. Corrigido tratando `0.0` como ausente
  nesses campos.
- Arquivos: `data/prices.py` (`obter_indicadores`, `_pct_ou_none`),
  `app.py` (painel INDICADORES).
- Testes: `compileall` limpo; `obter_indicadores` rodado contra dado
  real pros 4 tickers de teste, confirmando valores corretos e o `None`
  do bug do ITUB4; AppTest em todas as 9 seções sem exceção; conferido
  via `at.markdown` que a tabela FUNDAMENTOS renderiza de verdade.

## 2026-09-25 (redesign — ETAPA 3: MACRO)

- **Focus multi-ano:** tabela FOCUS IPCA/SELIC na aba MACRO passou de
  2 colunas (ano atual + seguinte) pra 3 (ano atual + dois seguintes),
  mesma fonte (Olinda/BC), sem chamada extra por ano (já buscava um
  request por ano/indicador).
- **Painel CENÁRIO GLOBAL (novo):** ouro, petróleo Brent/WTI, minério de
  ferro (SGX TSI CFR China), Treasuries 10 anos e VIX — preço + variação
  do dia, via yfinance (mesmo mecanismo de lote já usado pros mercados
  globais da aba MERCADO). Agenda econômica/próxima reunião do Copom
  ficam de fora por enquanto: exigiria uma fonte de calendário confiável
  que o projeto não tem hoje (não inventamos datas).
- Arquivos: `config.py` (`CENARIO_GLOBAL`), `data/macro.py`
  (`obter_cenario_global`, `_focus_multi_ano`), `ui/macro_tab.py`.
- Testes: `compileall` limpo; `obter_cenario_global`/`obter_focus_ipca`/
  `obter_focus_selic` rodados contra dado real (6/6 itens do cenário
  global, 3 anos em ambos os Focus); AppTest em todas as 9 seções
  (instância nova por aba, sem exceção).

## 2026-09-24 (modo autônomo 3 — bugs P0/P1)

- **P0.1 — indicadores (P/L, P/VP, DY, valor de mercado) voltaram a
  funcionar:** estavam todos "—" em produção (Yahoo bloqueando `tk.info`
  em IP de datacenter). Corrigido com sessão `curl_cffi` (impersonate
  Chrome) + fallback pra sessão padrão, cache de 12h e fallback pro
  último valor válido conhecido se a coleta do momento falhar.
- **PRIORIDADE 1/2 — notícias de BDR (MELI34 e outras) não apareciam:**
  causa raiz eram dois bugs genéricos de normalização de nome de empresa
  (sufixo jurídico em inglês não removido do longName do yfinance,
  quebrando o filtro de relevância; busca só tentava o nome legal/ticker
  da B3, nunca o ticker/nome originais). Corrigido com sufixos em inglês
  no regex de limpeza + `config.TICKER_ALIASES` (genérico, qualquer
  ticker pode ganhar aliases) + busca multi-termo com dedup. MELI34
  testado de verdade: 0 → 3 notícias reais.
- **P0.4 — formatação/filtro de NEWS:** filtro de ticker restrito à
  watchlist (não mostra mais código de contrato futuro tipo WDOV26),
  ticker duplicado no prefixo da manchete corrigido, páginas de
  perfil/cotação sem conteúdo real ("Alpargatas (ALPA4)") filtradas,
  janela de tempo (48h/5 dias) explícita no caption.
- **P0.3 — coletor local agendado:** tarefa criada no Agendador de
  Tarefas do Windows (dias úteis, 7h-20h, a cada 30min, `pythonw.exe`
  sem janela). Achado real ajustando pra `pythonw`: `sys.stdout`/
  `sys.stderr` podem vir `None` sob esse modo, e os módulos de coleta
  usam `print()` — corrigido com um sink seguro antes de qualquer
  import. Genial/XP continuam bloqueadas mesmo localmente (rede desta
  máquina também bloqueia) — infraestrutura de agendamento funcional,
  mas ainda sem coletar dado novo dessas duas casas especificamente.
- **P0.5 — curva pré:** rótulo "Última (dd/mm)" em vez de "Hoje" quando
  a publicação da ANBIMA não é do dia atual.

- **P0.2/PRIORIDADE 3 — mapa do mercado sem +NaN% e sem tooltip
  técnico:** causa raiz era a agregação automática do `px.treemap` pros
  nós de setor/raiz (às vezes indefinida) + hover padrão mostrando nomes
  de coluna (`labels=`, `parent=` etc). Reescrito com `go.Treemap`
  manual — cada nó com cor/texto/hover 100% explícitos, sem nada
  automático do Plotly. Adicionada legenda de cor.

- **P4 — aba CVM ativada:** trabalho pronto de outra sessão (encerrada),
  assumido e testado. Documentos oficiais (fato relevante, comunicado,
  resultados trimestrais/anuais, proventos, calendário) da watchlist,
  resumo sob demanda, selo CONFIRMADA em notícias quando bate com um
  filing oficial da CVM, painel na EQUITY. Adaptado pra reusar
  `research_itens` em vez de criar tabela nova no Supabase.

- **Resumos e acesso às matérias (NEWS/TOP MERCADO):** matéria curta
  ganha resumo proporcional em vez de "conteúdo muito curto" (limiar
  200→60 chars); fragmentos curtos de fontes diferentes são combinados
  + manchetes antes de desistir de vez; botão "ABRIR MATÉRIA ↗" agora
  no topo do card (não precisa esperar o resumo); links por veículo com
  ícone ↗. Medição em 20 itens: 15/20 (75%), mas as 5 falhas foram
  todas por limite de cota do Groq (rodando em sequência rápida no
  teste) — zero falhas por conteúdo curto/indisponível.

- **REDESIGN DO TERMINAL — ETAPA 1 (fundação):** reset de zoom
  universal em todos os gráficos Plotly (`ui/graficos.py` — troca de
  ticker/período já reseta sozinha, mais um botão manual; achado real:
  nenhum gráfico tinha `key=`, por isso o zoom "grudava" ao trocar de
  filtro); busca/autocomplete de ativo (`ui/busca.py`, por ticker ou
  nome, sem chamada de rede por tecla) substituindo o campo que exigia
  ticker exato na sidebar. Bug de performance pego antes de commitar
  (nomes buscados ao vivo levavam 30s+ pra montar a lista) e corrigido
  com uma tabela estática de nomes. Plano completo das próximas etapas
  em `.claude/plans/`.

- **REDESIGN DO TERMINAL — ETAPA 2 (VISÃO GERAL):** nova aba "0 VISÃO
  GERAL", agora a home padrão do app — mercado agora (cards), gráfico
  do IBOV, altas/baixas, mais negociados, setorial, notícias, mercados
  globais, watchlist. Zero coleta nova — reaproveita funções já
  existentes de MERCADO/NEWS/MACRO direto. Navegação renumerada pra
  0-9 (VISÃO GERAL=0), abas reordenadas pra bater com o pedido.

## 2026-09-24 (sessão anterior)

- **Letreiro (ticker tape) maior:** fonte de ~12px pra ~14px, mais espaço
  entre itens, ticker da watchlist em negrito, `padding-top` do conteúdo
  ajustado pra faixa fixa (agora mais alta) não cobrir nada.
- **Correção urgente — NEWS/TOP MERCADO:** lentidão (lista envolvida em
  `st.fragment`, reruns não recarregam mais a aba inteira), agrupamento de
  notícias reescrito (funde manchetes sobre o mesmo fato mesmo com redação
  diferente, via entidades em comum + janela de 24h — antes só comparava
  contra o último grupo aberto), ícone `↗` de abertura direta por linha,
  scroll horizontal/corte de conteúdo corrigido (`min-width:0` nas colunas
  do `st.columns()`), coluna de ticker vazia removida (vira prefixo
  inline), tooltip nativo da manchete removido (cobria o `st.dialog`
  aberto por cima de qualquer coisa da página — mantido só no selo).
- **T8 (modo autônomo 2) — lives da Genial no YouTube:** mecanismo
  completo implementado e testado com dados reais
  (`data/research/genial_lives.py` - identifica Morning Call/Resumo da
  Manhã/Fechamento/Podcast Genial Analisa/Estratégia em Ação/Conversa com
  Zé Márcio/Reunião do Copom pelo título do vídeo, extrai legenda
  automática em pt), mas **desligado por padrão**: o robots.txt do
  YouTube proíbe o feed usado pra listar vídeos pra bots genéricos, e
  este projeto sempre respeitou robots.txt em toda coleta - não fiz
  exceção sozinho. Decisão de religar ou não fica com o Rodrigo (ver
  AÇÕES MANUAIS PENDENTES em PROGRESSO.md).
- **T7 (modo autônomo 2):** painel COMPARATIVO DA WATCHLIST em EQUITY
  (preço/variação/P-L/P-VP/DY lado a lado pra todos os papéis da
  watchlist + melhor/pior desempenho do dia). Corrigido um rótulo
  enganoso pego no teste: "maior alta" podia mostrar um ticker negativo
  quando a watchlist inteira estava no vermelho — renomeado pra "melhor/
  pior desempenho", neutro quanto ao sinal.
- **T6 (modo autônomo 2):** NÃO implementado — `data/cvm.py`/
  `ui/cvm_tab.py` parecem prontos, mas estão sem commit (trabalho em
  andamento de outra sessão); integrar agora dependeria de uma interface
  que ainda pode mudar, e ativaria em produção uma aba que a outra sessão
  deixou de propósito atrás de um placeholder. Retomar quando ela
  commitar. Ver decisão registrada em PROGRESSO.md.
- **T4 (modo autônomo 2):** barra de status fixa com relógio de Brasília,
  indicador de pregão aberto/fechado e nota de atraso de cotação — dentro
  do mesmo fragment do letreiro, sem rerun extra.
- **T5 (modo autônomo 2):** NÃO implementado por decisão do próprio
  Rodrigo (mudança arquitetural grande) — layout de painéis
  arrastável/redimensionável fica só documentado em PROGRESSO.md como
  sugestão futura.
- **T3 (modo autônomo 2) — nova aba MERCADO:** visão ampla do pregão -
  termômetro, maiores altas/baixas, mais negociados, desempenho setorial
  (gráfico de barras), mapa de calor (treemap) e mercados globais (S&P
  500, Nasdaq, Dow, FTSE, DAX, Nikkei, Hang Seng, Xangai). Dados via lote
  único do yfinance sobre uma lista curada de blue chips do Ibovespa
  (`config.IBOVESPA_COMPOSICAO`, não a composição oficial completa - ver
  MANUAL.md). Curva de juros e agenda de Copom/resultados ficaram de
  fora de propósito (ver PROGRESSO.md, decisão registrada).
- **T2 (modo autônomo 2):** tooltips explicativos em VALOR DE MERCADO,
  P/L, P/VP, DIV. YIELD e nas médias móveis 20/50/200 (BETA já tinha).
- **T1 (modo autônomo 2) — resumo de NEWS estruturado + fallback por
  manchetes:** formato fixo (O QUE ACONTECEU/NÚMEROS/IMPACTO/PRÓXIMOS
  PASSOS, 5-8 linhas); quando todas as fontes do grupo falham a extração
  mas há 2+ manchetes diferentes cobrindo o fato, tenta um resumo mais
  curto só com as manchetes (nota "(resumo baseado nas manchetes)").
  Corrigido também um bug de renderização (`white-space: pre-line`
  faltando fazia o resumo virar uma linha só no card). Medido em amostra
  real de 20 grupos: 100% de sucesso via texto completo; fallback
  validado à parte com teste dirigido (mock forçando falha total).
- **`coletor_local.py` grava log em arquivo:** rodando sem janela pelo
  Agendador de Tarefas, o stdout não fica visível em lugar nenhum — agora
  grava também em `coletor_local.log` (raiz do projeto, rotativo: 1MB x 3
  arquivos), além do stdout de sempre. Testado rodando o script de
  verdade (Genial/XP continuam bloqueadas neste sandbox, como esperado —
  o log registrou a falha corretamente).
- **Diagnóstico Genial/XP mais rápido:** `testar_conexao()` de ambas
  (usada só pelo painel DIAGNÓSTICO DE FONTES, aba CONFIG) agora usa
  orçamento/timeout ≤5s por padrão, em vez do orçamento de 20s da coleta
  real — a coleta real (usada pelo `coletor_local.py`) continua com o
  orçamento cheio.
- **Bug real corrigido — RESEARCH ainda travava por causa da Genial:** o
  painel "NA SUA WATCHLIST" chamava `obter_recomendacoes()`/
  `obter_swing_trade()` da Genial direto, sem passar pelo gate
  `tentar_coleta_automatica` nem pelo cooldown do `coletar_pendentes` —
  eram dados só-ao-vivo (cache em memória, nunca gravados no Supabase),
  então a trava de até 20s continuava acontecendo nesse painel específico
  mesmo depois do resto da aba já pular a coleta. Corrigido em
  `ui/research_tab.py`: pula as duas chamadas quando a Genial está com
  coleta automática desligada.
- **Genial/XP no Cloud:** confirmado por diagnóstico real de produção que
  ambas ficam bloqueadas também no Streamlit Cloud (não só no sandbox de
  dev) — `tentar_coleta_automatica: False` pras duas; a aba RESEARCH só lê
  do Supabase pra elas, sem esperar tentativa de coleta. Coleta real fica
  a cargo do `coletor_local.py` rodando fora do Cloud.

## 2026-09-23

- **T10 (modo autônomo 2):** e-mails com acesso a painéis de admin
  (DIAGNÓSTICO DE FONTES) saem do código (`config.EMAILS_DIAGNOSTICO`
  fixo) e passam a vir de `st.secrets["admin"]["emails"]`, com fallback
  pro e-mail atual enquanto o secret não é colado — nada quebra antes
  disso. Motivo: repositório público não deve ter e-mail pessoal fixo no
  código-fonte.
- **T4/T5 (modo autônomo, auditoria + performance):** achados reais na
  auditoria — `_ultima_cotacao_indice_valida` (fallback do letreiro)
  tinha um decorator `@st.cache_data` indevido empilhado sobre
  `@st.cache_resource`, quebrando a garantia de estado compartilhado que
  o fallback dependia; `_buscar_next_data` da Genial era chamada 2x
  separadas por `obter_recomendacoes`/`obter_swing_trade` sem cache
  próprio, batendo na mesma página duas vezes por render da aba
  RESEARCH; a busca de 8-10 fontes independentes do TOP MERCADO era
  sequencial (paralelizada com `ThreadPoolExecutor`, ~3s em vez de
  vários segundos); a sequência de tentativas da Genial (HTTP/1.1 +
  outros perfis) não tinha orçamento de tempo total, podendo passar de
  100s numa falha ruim — limitado a ~20s.
- **T1 (modo autônomo 2):** leitura de chave/modelo do Groq centralizada
  em `config.obter_credenciais_groq()` (fallback pra
  `st.secrets["GROQ_API_KEY"]` na raiz se `[groq]` não tiver a chave) —
  usada por research e news, que antes liam `st.secrets` cada um do seu
  jeito.
- Correções de produção (prefs de abas novas, letreiro "--", relevância/
  duplicata de notícias entre tickers, retenção de 5 dias) — ver commits
  anteriores a este changelog.

## Antes deste changelog

Ver histórico do git (`git log`) e `PROGRESSO.md` — o changelog começou
a ser mantido a partir do modo autônomo 2.

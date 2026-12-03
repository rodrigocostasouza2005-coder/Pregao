# Auditoria — Reformulação do Perfil da Empresa em 5 blocos (2026-12-03)

**Missão:** Fase 1 (auditoria) da missão "Research & Valuation como plataforma institucional".
Frente específica: reformular ANÁLISES > Perfil da Empresa. **SÓ AUDITORIA + PLANO, ZERO CÓDIGO
NOVO** — nenhum arquivo de código foi alterado nesta sessão, só este documento.

**Pedido literal do Rodrigo:** hoje o Perfil da Empresa "apresenta informações insuficientes e
muitos campos vazios". Pediu 5 blocos: **A.** o negócio · **B.** vantagens competitivas · **C.**
qualidade da gestão · **D.** momento atual · **E.** riscos da tese. Regra explícita: toda
informação com fonte/data/confiança; sem dado, "Não disponível" — nunca fabricar.

**Como esta auditoria foi feita:** leitura completa do código real (`data/empresa_perfil.py`,
`data/prices.py`, `data/research/comparador.py`, `data/research/resumir.py`, `data/research/
store.py`, `data/market_researcher.py`, `data/radar.py`, `data/cvm.py`, `ui/coordenador_tab.py`,
`ui/visao_360_tab.py`) + teste real contra rede (yfinance `.info`, sem mock) para PETR4, WEGE3 e
ITUB4 (petróleo, bens de capital industrial, banco — três setores distintos) + execução da suíte
de testes existente.

---

## 0. O que já existe hoje (mapa do código real)

O Perfil da Empresa **não é uma aba vazia para reconstruir do zero** — já existe uma camada de
consolidação madura, `data/empresa_perfil.py:obter_perfil_empresa(ticker)`, construída em
2026-11-12/13 e revisada em várias missões desde então (última: PR #372, auditoria de integridade
analítica 2026-11-28/29). Ela responde **18 perguntas fixas** de equity research, cada uma com
`pergunta` / `fonte_primaria` / `dado` / `evidencias` / `disponivel` / `motivo_indisponivel`. É
**função pura**: zero chamada de IA nova, zero requisição de rede nova — só reconsolida o que
3 módulos já coletam:

| Fonte | Módulo | O que entrega |
|---|---|---|
| yfinance `tk.info` | `data/prices.py:obter_indicadores` | P/L, P/VP, margens, dívida líquida, dívida/EBITDA, FCL, dividend yield, beta, ROE, receita/lucro YoY, payout ratio |
| yfinance `tk.info` (mesmo `.info`, zero request extra) | `data/prices.py:obter_perfil_institucional` | resumo institucional (`longBusinessSummary`), setor, indústria, país, website, funcionários |
| Research consolidado (Groq, já persistido) | `data/research/comparador.py:comparar_ticker` | premissas/projeções/riscos por casa, ROE/ROIC real (CVM), dispersão de preço-alvo, divergência de recomendação, divergência de premissas, evolução histórica |
| Metadado de notícia | `data/news.py:obter_noticias` | título/data/veículo/link (nunca resumo editorial) |

A regra "sem dado, nunca inventa" **já está implementada e é o princípio central do módulo**: cada
uma das 18 perguntas carrega `disponivel: bool` + `motivo_indisponivel` explícito quando falsa — já
confirmado por `tests/test_empresa_perfil.py` (20 testes, todos verdes) e
`tests/test_coordenador_tab_perfil_empresa.py` (17 testes, todos verdes). Rodei os dois agora:

```
python -m pytest tests/test_empresa_perfil.py -q          → 20 passed
python -m pytest tests/test_coordenador_tab_perfil_empresa.py -q  → 17 passed
```

A tela é renderizada em dois lugares com o MESMO dado (`obter_perfil_para_tela`, cache 1h):
- `ui/coordenador_tab.py:render_perfil_empresa_tab` — ANÁLISES > Perfil da Empresa, coluna única.
- `ui/visao_360_tab.py:_render_visao_executiva` — Visão 360, em grade 2x2 (O negócio / Momento
  atual / Riscos / Posicionamento competitivo), com uma nota agregada de "sem cobertura de
  research" acima dos 4 blocos em vez de repetir o motivo em cada pergunta vazia.

**Por que o Rodrigo ainda vê "campos vazios" apesar disso tudo já existir:** a cobertura real
depende inteiramente de **alguma casa de research monitorada ter publicado sobre aquele ticker
específico, usando palavras-chave específicas** (ver seção 1-B). Fora do research, cobre só fatos
numéricos diretos do yfinance. Para ~metade das 18 perguntas (concorrentes, posição competitiva,
vantagens competitivas, estrutura de custo) **não existe nenhum campo estruturado dedicado em
lugar nenhum do projeto** — a única chance de ter algo é um trecho de research bater por acaso numa
lista fixa de palavras-chave (`_PALAVRAS_CONCORRENTES` etc.). Sem cobertura de research para o
ticker, ou com cobertura mas sem o trecho exato mencionando o assunto, a pergunta fica
`disponivel=False` — exatamente o "campo vazio" que o Rodrigo está vendo, e é o comportamento
correto dado o princípio de nunca inventar. O problema não é um bug: é que **as fontes de dado
estruturado real do projeto hoje simplesmente não cobrem metade do que ele está pedindo.**

Os blocos C (qualidade da gestão) e boa parte de B (market share, barreiras de entrada formais,
poder de precificação, economia de escala) **não têm NENHUMA cobertura hoje, nem parcial** — nem
campo dedicado, nem heurística de palavra-chave. Isso é novo em relação ao que já existe.

---

## 1. Teste real contra yfinance `.info` (PETR4, WEGE3, ITUB4 — rede real, sem mock)

Rodei `yf.Ticker("PETR4.SA"|"WEGE3.SA"|"ITUB4.SA").info` agora (script descartável, não commitado)
e testei explicitamente os campos que o pedido do Rodrigo sugere (market share, poder de
precificação, concorrentes, risco de governança) contra o que o yfinance genuinamente retorna
para tickers brasileiros:

| Campo | PETR4 | WEGE3 | ITUB4 | Conclusão |
|---|---|---|---|---|
| `longBusinessSummary`, `sector`, `industry`, `country`, `website` | presente | presente | presente | **real, já usado** (`obter_perfil_institucional`) |
| `fullTimeEmployees` | presente | presente | **ausente** | real quando existe; BDR/alguns bancos não reportam — já tratado como `None`, nunca inventado |
| `marketCap`, `enterpriseValue`, `sharesOutstanding`, `floatShares` | presente | presente | presente | **real, NUNCA exposto hoje** — `floatShares`/`sharesOutstanding` dariam free float real (proxy parcial de liquidez/estrutura societária, não de "barreira de entrada") |
| `heldPercentInsiders`, `heldPercentInstitutions` | presente | presente | presente | **real, NUNCA exposto hoje** — concentração acionária (insider ownership alto pode sinalizar controle familiar/fundador, relevante para bloco C) |
| `payoutRatio`, `dividendRate`, `dividendYield`, `fiveYearAvgDividendYield` | presente | presente | presente | `dividend_yield`/`payout_ratio` já expostos; `fiveYearAvgDividendYield` **nunca exposto** — seria o fato numérico mais próximo de "política de dividendos histórica" que existe hoje, mas é só 1 número (média 5 anos), não uma série/narrativa |
| `companyOfficers` (nome + cargo do board executivo) | presente (10 nomes) | presente (10 nomes) | presente (10 nomes) | **real, nomes e cargos verdadeiros, NUNCA exposto** — dá "quem são os executivos" de fato, mas... |
| `companyOfficers[].exercisedValue/unexercisedValue` (remuneração) | `0` fixo | `0` fixo | `0` fixo | **placeholder, não é dado real** para tickers brasileiros — yfinance não reporta remuneração de executivo de empresa BR (campo existe no schema mas sempre zerado); **não dá para expor como "remuneração de executivos" sem mentir** |
| `auditRisk`, `boardRisk`, `compensationRisk`, `overallRisk`, `governanceEpochDate` | **ausente** | **ausente** | **ausente** | confirmado contra rede real: yfinance **não calcula score de governança para tickers brasileiros** (esses campos existem na lib, mas só vêm populados pra ações listadas nos EUA) — não é bug do projeto, é limitação real da fonte |
| `recommendationKey`, `numberOfAnalystOpinions`, `targetMeanPrice` | presente | presente | presente | já coberto por outro caminho (`comparador.py` consenso entre casas monitoradas) — redundante expor de novo via yfinance |
| `marketShare` | **não existe** | **não existe** | **não existe** | confirmado: **não existe esse campo no yfinance**, para nenhum dos 3 setores testados |
| `pricingPower` | **não existe** | **não existe** | **não existe** | confirmado: não existe |
| `competitors` | **não existe** | **não existe** | **não existe** | confirmado: não existe |

**Conclusão do teste real:** yfinance tem alguns campos estruturados reais hoje **nunca
expostos** (free float, concentração acionária, nomes/cargos do board, média histórica de 5 anos
de dividend yield) que dão cobertura **parcial e indireta** a pedaços do bloco C (governança básica,
quem são os executivos) e do bloco A (onde atua/estrutura societária). Mas **não existe, em
nenhuma fonte gratuita hoje no projeto, dado estruturado real para**: market share numérico,
poder de precificação, barreiras de entrada formais, remuneração real de executivos, histórico de
M&A, ou track record de alocação de capital ano a ano. Esses são genuinamente qualitativos —
dependem de research/texto, não de API.

---

## 2. Outras fontes internas relevantes (além de yfinance) encontradas na leitura do código

- **`data/cvm.py`** — feed de documentos oficiais CVM (Fato Relevante, Comunicado ao Mercado,
  Aviso aos Acionistas/Proventos, Calendário de Eventos). Fonte real e gratuita, mas é um **feed
  vivo com retenção de só `RETENCAO_DIAS = 5` dias** (`apagar_documentos_antigos`) — não guarda
  histórico. Um "Fato Relevante" categorizado poderia, em teoria, sinalizar M&A recente (fusão/
  aquisição anunciada), mas **hoje nada classifica o conteúdo do Fato Relevante por assunto** (M&A
  vs. mudança de diretoria vs. renegociação de dívida etc.) — isso exigiria ler o texto do
  documento (link PDF/HTML) e classificar, o que o módulo não faz hoje.
- **`data/market_researcher.py:historico_fundamentos` → `earnings_reviewer.serie_historica_br`** —
  série trimestral real via CVM (só Brasil) com ROIC/ROE e tendência. Já é consumido indiretamente
  por `comparador.py:_roic_mais_recente`, mas só o ROIC **mais recente + tendência** chega ao
  Perfil da Empresa hoje — a série completa (histórico multi-trimestre) existe no módulo mas não é
  repassada. Essa série é o candidato mais forte do projeto para aproximar "alocação de capital
  histórica" (ROIC sustentado/crescente é o proxy quantitativo padrão de boa alocação de capital),
  mas ainda é um proxy — não é "o que a diretoria fez com o capital" em texto.
- **`data/radar.py:comparaveis_setor`** — mediana de P/L/P/VP/DY entre pares do mesmo setor
  (universo Ibovespa, ~84 papéis). É o único dado estrutural de **posicionamento relativo** que o
  projeto calcula hoje — não é market share (não usa receita/volume de mercado), mas indica se a
  empresa negocia com prêmio/desconto sobre o setor, o que é um sinal indireto de poder de
  precificação percebido pelo mercado.
- **`data/radar.py:_alertas_qualidade`** — alertas determinísticos (P/L negativo, margem líquida
  negativa, dívida/EBITDA > 4x) já calculados e expostos em outra tela (Valuation Radar), mas
  **não repassados ao Perfil da Empresa** hoje — encaixariam diretamente no bloco E (riscos
  financeiros).
- **`data/research/resumir.py` / `store.py`** — a pipeline de research (Groq) extrai hoje apenas
  `preco_alvo`, `recomendacao`, `premissas` (lista de texto), `projecoes` (receita/EBITDA/lucro) e
  `riscos` (lista de texto) de cada relatório. **Não existe extração estruturada de**: tese de
  M&A, avaliação de qualidade de gestão, estrutura de capital alocado, ou qualquer campo dedicado
  de governança/vantagem competitiva — o único mecanismo hoje é o filtro de palavra-chave sobre
  `premissas`+`riscos` já extraídos (mesmo texto, busca determinística, zero IA nova) usado em
  `empresa_perfil.py` para concorrentes/posição competitiva/vantagem competitiva/estrutura de
  custo/drivers de receita/uso de capital.

---

## 3. Bloco A — O negócio

**Pedido:** o que faz, como ganha dinheiro, segmentos, distribuição de receita, mercados,
produtos/serviços.

| Item pedido | Hoje | Fonte real disponível | Categoria |
|---|---|---|---|
| O que a empresa faz | **Existe** (`o_que_a_empresa_faz`) | yfinance `longBusinessSummary` | (a) estruturado real, já exposto |
| Como ganha dinheiro | **Existe**, mas é o MESMO texto de "o que faz" (yfinance não separa) | idem | (a) já exposto, mas é repetição, não um campo próprio |
| Produtos/serviços | **Existe**, mesmo texto repassado integral (não fragmentado) | idem | (a) já exposto, cobertura fraca |
| Clientes principais | **Existe**, mesmo texto | idem | (a) já exposto, cobertura fraca — `longBusinessSummary` raramente nomeia clientes específicos |
| Segmentos de negócio | **Existe**, mesmo texto | idem | (a) já exposto, cobertura fraca |
| Onde atua geograficamente | **Existe** (país-sede + resumo) | yfinance `country` | (a) já exposto, mas é só país-sede, não mapa de operação real |
| **Distribuição de receita por segmento/região (%)** | **Não existe** | yfinance **não tem** breakdown de receita por segmento para tickers BR (testado: nenhum dos 3 campos de segmento retornou dado estruturado); CVM tem demonstrações financeiras completas (notas explicativas segmentadas), mas **extrair isso exigiria parsing de DFP/ITR em PDF/XBRL**, fora do que `data/cvm.py` faz hoje (só metadado de documento, não conteúdo financeiro estruturado) | (c) inviável sem trabalho pesado novo — não é fonte paga, mas é parsing de demonstrativo financeiro completo, não um gap pequeno |

**Resumo do bloco A:** cobertura real existe, mas é **1 único texto genérico (`longBusinessSummary`)
reaproveitado para 6 perguntas diferentes** — por isso "parece vazio/repetitivo" mesmo quando
`disponivel=True`. O gap de verdade (distribuição de receita por segmento) não tem fonte estruturada
gratuita no projeto hoje. **Esforço:** baixo para reorganizar a apresentação (ex.: mostrar o resumo
1 vez só, com um rótulo "resumo institucional da empresa" em vez de repetir 6 subtítulos com o
mesmo texto) — já é puramente um problema de UI/apresentação, zero dado novo necessário. Esforço
médio/alto se quiser de fato segmentar receita (exigiria parsing de XBRL/DFP da CVM, trabalho de
pipeline novo, não coberto nesta auditoria).

---

## 4. Bloco B — Vantagens competitivas

**Pedido:** market share, barreiras de entrada, poder de precificação, força de marca, economia de
escala, dependência de fornecedores/clientes.

| Item pedido | Hoje | Fonte real disponível | Categoria |
|---|---|---|---|
| Concorrentes | **Existe, parcial** (`concorrentes`) — só se algum research mencionar via palavra-chave | research (premissas/riscos, filtro de palavra-chave já implementado) | (b) já funciona quando há research; quando não há, zero alternativa |
| Posição competitiva | **Existe, parcial** (`posicao_competitiva`) — idem | idem | (b) idem |
| Vantagens competitivas (genérico) | **Existe, parcial** (`vantagens_competitivas`) — idem | idem | (b) idem |
| **Market share numérico** | **Não existe** | confirmado contra rede real: **não existe no yfinance**; não existe outra fonte gratuita estruturada no projeto (exigiria dado setorial de consultoria/associação de classe, ex.: ANFAVEA para montadoras, FEBRABAN para bancos — nenhuma integrada) | (c) inviável sem fonte paga/nova nesta versão |
| **Barreiras de entrada (formais: regulatório, capital, patente)** | **Não existe campo dedicado** — só apareceria por acaso num trecho de research com a palavra "barreira de entrada" (já na lista de palavras-chave de `vantagens_competitivas`) | research (texto livre, quando existir) | (b) síntese de IA sobre texto já coletado, quando há cobertura; (c) senão, não automatizável sem research dedicado |
| **Poder de precificação** | **Não existe campo dedicado** | proxy indireto: `comparaveis_setor` (P/L premium vs. mediana do setor) é sinal de mercado, não poder de precificação real; research com menção explícita (não está nas palavras-chave atuais, poderia ser adicionado) | (b) síntese de IA/keyword sobre texto já coletado (ampliando a lista de palavras-chave) + (a) proxy quantitativo fraco (prêmio de múltiplo) já calculável |
| **Força de marca** | **Não existe** | nenhuma fonte estruturada no projeto; só apareceria em texto livre de research se mencionado ("marca forte" já está na lista de palavras-chave de `vantagens_competitivas`) | (b) síntese de IA sobre texto já coletado, quando há cobertura |
| **Economia de escala** | Já está na lista de palavras-chave de `vantagens_competitivas` | research (texto) | (b) já implementado como parte do campo combinado, não como pergunta própria |
| **Dependência de fornecedores/clientes (concentração)** | **Não existe** | nenhuma fonte estruturada (CVM tem isso em notas explicativas de DFP, não extraído); só research se mencionar explicitamente (não está na lista de palavras-chave atual, mas poderia ser adicionado: "principal cliente", "concentração de fornecedores" etc.) | (b) síntese de IA sobre texto já coletado, se ampliar palavras-chave; (c) senão inviável sem parsing de demonstrativo |

**Resumo do bloco B:** é o bloco com a **maior lacuna real**. Market share e poder de precificação
numérico **não são automatizáveis hoje sem fonte paga/nova** (confirmado contra rede real, não é
suposição). O que dá para fazer sem fonte nova é **ampliar a cobertura qualitativa via research já
coletado**: hoje `vantagens_competitivas` é 1 campo genérico que mistura barreira de entrada + marca
+ economia de escala; poderia virar 3-4 perguntas próprias (mesma técnica de palavra-chave sobre o
mesmo texto já extraído, zero IA nova) — mas o resultado só existe quando alguma casa de research
menciona o assunto explicitamente, e hoje a cobertura de research por ticker é desigual (ver
`_render_cobertura_research` em `ui/visao_360_tab.py`, que já avisa quando não há nenhuma casa
monitorando o ativo). **Esforço:** baixo para desmembrar `vantagens_competitivas` em sub-perguntas
com novas listas de palavras-chave (reaproveita 100% do mecanismo existente). Alto/inviável para
market share e poder de precificação numérico de verdade.

---

## 5. Bloco C — Qualidade da gestão

**Pedido:** alocação de capital histórica, governança, remuneração de executivos, política de
dividendos, M&A.

| Item pedido | Hoje | Fonte real disponível | Categoria |
|---|---|---|---|
| **Tudo** | **Nenhuma cobertura, nem parcial** — não existe nenhum campo em `empresa_perfil.py` hoje que toque qualquer um destes 5 itens | ver linhas abaixo | — |
| Alocação de capital histórica (track record) | não existe | proxy quantitativo real: série de ROIC/ROE trimestral via CVM já calculada em `historico_fundamentos`/`serie_historica_br`, mas só o valor MAIS RECENTE + tendência chega ao Comparador hoje — a série completa existe no módulo e não é repassada; é um proxy (ROIC sustentado = alocação eficiente), não o "o que a diretoria decidiu fazer com o capital" em texto | (a) dado estruturado real, parcialmente coletado, nunca exposto como série; precisaria repassar a série completa, não só o ponto mais recente |
| Governança (estrutura, conselho) | não existe | yfinance `heldPercentInsiders`/`heldPercentInstitutions` (concentração acionária real) + `companyOfficers` (nomes/cargos reais do board executivo, confirmado contra rede real para os 3 tickers testados); scores formais de governança (`auditRisk`/`boardRisk`/etc.) **confirmados ausentes para tickers BR** — não é limitação do projeto, é limitação real do yfinance para o mercado brasileiro | (a) dado estruturado real (concentração + nomes/cargos), nunca exposto; score formal de governança: (c) inviável sem fonte paga (ex.: ISS, Glass Lewis, ou relatório de governança da própria B3/IBGC) |
| Remuneração de executivos | não existe | yfinance retorna o campo mas **sempre zerado para tickers BR** (confirmado: `exercisedValue`/`unexercisedValue` = 0 fixo nos 3 testes) — **não é dado real, não pode ser exposto como se fosse**; dado real existiria no Formulário de Referência da CVM (item 13, remuneração de administradores), mas isso **não é coletado por `data/cvm.py` hoje** (só IPE/FCA, não o Formulário de Referência completo) | (c) inviável com as fontes atuais; daria para automatizar com parsing novo do Formulário de Referência da CVM (gratuito, mas trabalho de pipeline novo, não um gap pequeno) |
| Política de dividendos (histórico/consistência) | parcialmente (dividend yield atual já exposto; `payout_ratio` atual já exposto, não repassado ao Perfil) | yfinance `fiveYearAvgDividendYield` (média 5 anos, nunca exposto) dá 1 ponto de comparação histórica; CVM `data/cvm.py` categoriza "Aviso aos Acionistas"/"Relatório Proventos" mas é **feed vivo de 5 dias**, sem histórico persistido — não dá para montar track record de anos a partir disso hoje | (a) parcial (snapshot atual + média 5 anos), nunca exposto no Perfil; histórico completo multi-ano: (c) inviável sem persistir o feed CVM ao longo do tempo (mudança de retenção, decisão de produto separada) |
| M&A (histórico e pipeline) | não existe | `data/cvm.py` categoriza "Fato Relevante" como tipo, mas **não classifica o CONTEÚDO** do Fato Relevante (poderia ser M&A, poderia ser qualquer outra coisa) — exigiria ler o texto/PDF do documento e classificar por assunto, o que não existe hoje; alternativa: research (texto) se alguma casa mencionar M&A explicitamente (não está nas palavras-chave atuais, poderia ser adicionado) | (b) síntese de IA sobre research já coletado, se ampliar palavras-chave (cobertura dependente/incerta); (c) classificação de Fato Relevante por assunto real exigiria ler o conteúdo do documento — hoje só se tem o metadado (categoria/data/link), não o texto — isso é trabalho de pipeline novo, não um gap pequeno |

**Resumo do bloco C:** é o bloco **mais vazio de todos — zero cobertura hoje, mesmo parcial**. É
também o bloco com o **maior risco de "parecer institucional, mas não ser"**: remuneração de
executivos especificamente **não pode ser implementada com os campos atuais do yfinance** sem
mostrar zero fixo como se fosse dado real — isso violaria a regra central do próprio módulo (nunca
inventar). O caminho realista de curto prazo é: (1) expor concentração acionária + nomes/cargos do
board (dado real, zero custo, zero IA nova); (2) expor a série completa de ROIC/ROE como proxy de
alocação de capital (dado real já calculado, só não repassado); (3) ampliar palavras-chave de
research para M&A/governança (reaproveita mecanismo existente, cobertura incerta). Remuneração real
de executivos e histórico de M&A classificado **ficam de fora nesta rodada** — exigiriam parsing
novo do Formulário de Referência da CVM (gratuito, mas é um coletor novo inteiro, não um ajuste).

---

## 6. Bloco D — Momento atual

**Pedido:** resultados recentes, pressão sobre margens, catalisadores, riscos operacionais,
perspectiva setorial.

| Item pedido | Hoje | Fonte real disponível | Categoria |
|---|---|---|---|
| Resultados recentes | **Parcial** — indicadores atuais (margens, ROE, receita/lucro YoY) já expostos; não há "o que saiu no último resultado" em texto | yfinance (indicadores atuais) + CVM `data/cvm.py` categoria RESULTADOS (Demonstrações Financeiras/Press-release) já cataloga o documento, mas feed vivo de 5 dias, sem resumo de conteúdo | (a) indicadores numéricos já expostos; (b) resumo textual do resultado exigiria IA sobre o conteúdo do documento (não feito hoje) |
| Pressão sobre margens | **Existe** (`pressoes_de_margem`) — margens atuais (yfinance) + projeção de margem por casa + research qualitativo | yfinance + research | (a)+(b) já implementado, cobertura real |
| Catalisadores | **Não está no Perfil da Empresa**, mas existe em outro módulo (`data/market_makers.py:contexto_ticker` → `catalisadores`, usado no Radar/Market Makers, CVM real) — não repassado ao Perfil | CVM (calendário de eventos/resultados) | (a) dado estruturado real, já calculado em outro módulo do projeto, nunca repassado ao Perfil da Empresa |
| Riscos operacionais | **Existe, mas misturado** — `riscos` (research, campo dedicado) cobre risco em geral, não separado por tipo (operacional vs. financeiro vs. regulatório); `_alertas_qualidade` (P/L negativo, margem negativa, dívida/EBITDA alta) é determinístico e real, mas não repassado ao Perfil | research (texto, campo dedicado) + `data/radar.py:_alertas_qualidade` (nunca repassado) | (a) parte quantitativa (alertas) real, nunca exposta; (b) parte qualitativa já existe via research |
| Perspectiva setorial | **Não existe no Perfil da Empresa** — existe conteúdo de setor no Morning Call (`data/radar_setorial.py`: notícias do setor + contexto didático fixo por setor, sem IA), mas é editorial fixo por setor (catálogo), não específico da empresa, e não é consumido pelo Perfil | notícias do setor (`data/news.py:obter_top_mercado`) + contexto didático fixo (catálogo, não gerado) | (a) dado real existente em outro módulo (notícias setoriais), nunca repassado; contexto didático é catálogo fixo pré-escrito, não é "perspectiva" calculada |

**Resumo do bloco D:** é o bloco com a **melhor base de reaproveitamento**: catalisadores reais
(CVM) e alertas de qualidade (determinísticos) já existem em outros módulos do projeto, calculados
com dado real, e simplesmente **nunca são repassados para `obter_perfil_empresa`** — isso é a
correção de menor esforço de toda a auditoria (reaproveitar função já pronta, mesmo princípio de
zero requisição nova já documentado no próprio módulo). Resultado recente em texto e perspectiva
setorial específica da empresa continuam exigindo síntese de IA sobre conteúdo que hoje só existe
como metadado (não o texto do documento).

---

## 7. Bloco E — Riscos da tese

**Pedido:** financeiro, operacional, regulatório, competitivo, macro.

| Item pedido | Hoje | Fonte real disponível | Categoria |
|---|---|---|---|
| Risco financeiro (dívida, liquidez) | **Existe, implícito** — `divida`/`geracao_de_caixa` (yfinance, fatos numéricos) já no Perfil; `_alertas_qualidade` (dívida/EBITDA > 4x, margem negativa, P/L negativo) real e determinístico, mas **não repassado** | yfinance (já exposto) + `data/radar.py:_alertas_qualidade` (nunca repassado) | (a) dado real, parte já exposta, parte (alertas) nunca repassada |
| Risco operacional | **Existe, misturado em `riscos`** (research, não categorizado por tipo) | research (texto livre) | (b) já implementado, mas sem categorização por tipo de risco |
| Risco regulatório | **Existe, misturado em `riscos`** (idem) — sem campo dedicado | research (texto livre, se mencionar regulação/CVM/ANEEL/ANP etc. explicitamente) | (b) síntese de IA sobre texto já coletado, se filtrar por palavra-chave regulatória (não implementado hoje, mas mesmo mecanismo existente) |
| Risco competitivo | **Existe, misturado em `riscos`** (idem) | idem | (b) idem |
| Risco macro (câmbio, juros, commodity) | **Existe, misturado em `riscos`** (idem); beta (yfinance) já exposto como proxy quantitativo de sensibilidade a mercado | yfinance (beta, já exposto) + research (texto) | (a) beta já exposto; (b) texto livre se mencionar explicitamente |
| "O que quebraria a tese" | **Existe, campo dedicado** (`o_que_quebraria_a_tese`) — reusa riscos + divergência de premissas entre casas | research (campo dedicado, real) | (a)+(b) já implementado, é o melhor campo do módulo hoje |

**Resumo do bloco E:** é o bloco **tecnicamente mais maduro** — já tem campo dedicado
(`riscos`, `o_que_quebraria_a_tese`) com evidência rastreável (casa/data/link) e cobertura via
divergência entre casas. A lacuna real é que **todos os tipos de risco pedidos pelo Rodrigo
(financeiro/operacional/regulatório/competitivo/macro) caem hoje numa lista única não
categorizada** — para separar por tipo sem IA nova, a opção de menor esforço é aplicar o mesmo
mecanismo de palavra-chave (já usado em `_PALAVRAS_*`) para classificar cada trecho de risco
extraído em uma das 5 categorias, mais repassar `_alertas_qualidade` (determinístico, já calculado)
como a parte "risco financeiro" sempre presente quando aplicável.

---

## 8. Síntese por categoria (visão transversal, não por bloco)

### (a) Dado estruturado real, disponível hoje no projeto, nunca exposto no Perfil da Empresa
Zero custo de coleta nova, zero IA nova — é repasse/reorganização de dado que outro módulo já
calcula:
- `floatShares`, `sharesOutstanding`, `heldPercentInsiders`, `heldPercentInstitutions` (yfinance)
- `companyOfficers` (nomes/cargos reais do board executivo, yfinance)
- `fiveYearAvgDividendYield` (yfinance)
- Série completa de ROIC/ROE trimestral (`historico_fundamentos`/`serie_historica_br`, CVM) — hoje
  só o ponto mais recente + tendência chega ao Perfil
- `catalisadores` (CVM, via `data/market_makers.py:contexto_ticker`)
- `_alertas_qualidade` (P/L negativo, margem negativa, dívida/EBITDA alta — `data/radar.py`)
- `comparaveis_setor` (mediana de múltiplos do setor, proxy de posicionamento relativo)

**Esforço:** baixo. É o alvo natural de uma primeira PR de implementação — maior ganho de cobertura
por menor risco/esforço, e seguro à luz da regra de nunca inventar (tudo já é dado real coletado em
outro lugar do projeto).

### (b) Dado que exigiria síntese de IA (ou extensão do filtro de palavra-chave já existente) sobre texto já coletado
Cobertura condicionada a existir research publicado sobre o ticker e o trecho mencionar o assunto —
nunca garantida, mas não exige nova fonte nem novo custo de IA relevante se for extensão do
mecanismo de palavra-chave já usado (`_PALAVRAS_*`):
- Barreiras de entrada, poder de precificação, força de marca, dependência de fornecedores/clientes
  (desmembrando o atual `vantagens_competitivas` genérico)
- M&A (nova lista de palavras-chave)
- Categorização de risco por tipo (financeiro/operacional/regulatório/competitivo/macro) a partir do
  mesmo texto de `riscos` já extraído
- Resumo textual de resultado recente e perspectiva setorial específica (esses exigiriam de fato uma
  chamada de IA nova sobre o conteúdo do documento/notícia, não só filtro de palavra-chave — maior
  custo que os itens acima)

**Esforço:** baixo (filtro de palavra-chave, reaproveita mecanismo) a médio (resumo de IA sobre
conteúdo de documento, que hoje só existe como metadado).

### (c) Não automatizável hoje sem fonte paga nova ou trabalho de pipeline pesado (parsing de documento completo)
- Market share numérico (não existe em nenhuma fonte gratuita integrada)
- Poder de precificação como métrica própria (só proxy indireto via prêmio de múltiplo setorial)
- Remuneração real de executivos (yfinance retorna placeholder zerado para tickers BR; dado real
  existiria no Formulário de Referência CVM, não coletado hoje)
- Score formal de governança (yfinance não calcula para tickers BR; exigiria fonte paga — ISS, Glass
  Lewis — ou parsing do próprio Formulário de Referência/relatório de governança)
- Distribuição de receita por segmento/região (exigiria parsing de XBRL/DFP da CVM, não um ajuste
  pequeno)
- Histórico de M&A classificado por assunto real (o feed CVM hoje só tem metadado do documento, não
  o conteúdo — classificar exigiria ler o PDF/HTML de cada Fato Relevante)
- Política de dividendos como track record multi-ano (o feed CVM de proventos tem retenção de 5
  dias, sem histórico persistido — persistir isso é decisão de produto separada, fora desta
  auditoria)

---

## 9. Recomendação de sequenciamento (para a próxima fase, fora do escopo desta auditoria)

Não é parte do pedido desta missão implementar nada, mas como leitura direta do mapeamento acima,
a ordem de menor esforço para maior cobertura real seria:

1. **Repassar o que já existe em outros módulos** (categoria "a" da seção 8) para
   `obter_perfil_empresa` — maior ganho de cobertura, zero dado novo, zero IA nova, risco mínimo.
2. **Desmembrar `vantagens_competitivas` e ampliar palavras-chave** (categoria "b" de baixo
   esforço) — reaproveita 100% do mecanismo já testado, cobertura cresce conforme a base de
   research monitorada crescer (não depende de código novo para isso).
3. **Decidir explicitamente, com o Rodrigo, o que fazer com os itens da categoria "c"** — hoje a
   resposta correta para market share/poder de precificação/remuneração de executivos/governança
   formal é "Não disponível" com um motivo explícito (nunca um placeholder disfarçado de dado), a
   não ser que ele aprove uma fonte paga nova ou um coletor novo de Formulário de Referência da
   CVM (trabalho de pipeline, não um ajuste).

---

## 10. O que foi testado nesta auditoria (transparência de validação)

- `python -m pytest tests/test_empresa_perfil.py -q` → **20 passed**
- `python -m pytest tests/test_coordenador_tab_perfil_empresa.py -q` → **17 passed**
- `yf.Ticker("PETR4.SA"|"WEGE3.SA"|"ITUB4.SA").info` contra rede real (sem mock), script
  descartável, não commitado — resultado consolidado nas tabelas das seções 1-7.
- Leitura completa (não por amostragem) de `data/empresa_perfil.py`, `data/prices.py` (funções
  `obter_indicadores`/`obter_perfil_institucional`), `data/research/comparador.py`,
  `data/research/resumir.py`/`store.py` (contrato de extração), `data/market_researcher.py`,
  `data/radar.py` (`linha_valuation`/`comparaveis_setor`/`_alertas_qualidade`), `data/cvm.py`
  (cabeçalho/categorias), `ui/coordenador_tab.py` e `ui/visao_360_tab.py` (toda a cadeia de
  renderização do Perfil da Empresa nos dois lugares onde aparece).
- **Não testado** (fora do escopo desta auditoria, exigiria credencial/ambiente de produção):
  comportamento real do research consolidado contra Supabase em produção (este worktree não tem
  `SUPABASE_URL`/`SUPABASE_SECRET_KEY`); conteúdo real de um Fato Relevante CVM específico (só a
  estrutura do feed foi lida, não um documento individual).

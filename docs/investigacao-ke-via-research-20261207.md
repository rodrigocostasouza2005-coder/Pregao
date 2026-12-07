# Investigação: Ke via taxa de desconto publicada pelas casas de research

**Data:** 2026-12-07
**Escopo:** SÓ investigação — zero implementação de código de cálculo. Nenhuma linha de `valuation_setorial.py`/`premissas_automaticas.py` foi tocada.
**Gatilho:** continuação da auditoria P/VP Gordon (PR #415, `docs/auditoria-pvp-gordon-bancos-20261207.md`) — causa raiz confirmada: Ke via CAPM com Rf à vista (14,55%) produz Ke de 20-28% pra qualquer banco/seguradora, gap estrutural pro setor financeiro inteiro sob o regime de juros atual. Rodrigo propôs uma alternativa: em vez de recalcular Ke do zero via CAPM, usar as taxas médias que as próprias casas de research publicam nos relatórios (já coletados pelo projeto) — a lógica é que o analista real já embute sua visão de custo de capital no preço-alvo.

## Pergunta investigada

É viável, com dado REAL já coletado pelo PREGÃO, obter uma taxa de desconto (Ke/WACC) mais realista a partir do que as casas de research publicam — seja de forma explícita (a casa escreve o número) ou implícita (engenharia reversa a partir do preço-alvo publicado)?

## Metodologia

1. Leitura do schema real (`sql/research_premissas.sql`, `sql/research.sql`, `sql/ia_cache.sql`).
2. Leitura do código que escreve/lê essas tabelas (`data/research/store.py`, `data/research/resumir.py`, `data/research/comparador.py`, `data/research/historico.py`).
3. **Query real contra o Supabase de produção** (mesmo projeto usado pelo app em produção, URL confirmada em `.streamlit/secrets.toml`, chave `sb_secret_...` = service role, ignora RLS) — não uma simulação. Tabelas consultadas: `research_itens`, `research_premissas`, `resumos_ia_cache`, `research_itens_historico`, `research_recomendacoes_historico`.

## Achado principal (determina toda a resposta): `research_premissas` está vazia em produção

| Tabela | Linhas em produção (hoje) |
|---|---|
| `research_itens` (itens coletados, perecível 5 dias) | **24.828** |
| `research_premissas` (biblioteca PERMANENTE de premissas/projeções, viva desde 2026-10-30) | **0** |
| `research_itens` com `preco_alvo` numérico preenchido | **0** de 24.828 |
| `resumos_ia_cache` (cache global de resumos por IA) com `origem='research'` e `status='concluido'` | **1** (e esse único resumo não extraiu nenhum campo estruturado: `preco_alvo=None`, `recomendacao=None`, `tipo_documento=None`) |
| `research_recomendacoes_historico` (histórico Genial, único com dado estruturado "pronto" da fonte) | tabela **não existe** em produção (confirma achado já documentado em `sql/research.sql` linha ~73 e na auditoria de 2026-11-24) |
| `research_itens` da casa "Genial Analisa" hoje | **0** itens (nenhum item ativo dessa casa na janela de retenção atual) |

Isso significa que a pergunta "as casas publicam WACC/Ke explícito nos relatórios coletados?" não pôde ser respondida por busca em dado estruturado real pelo motivo mais básico possível: **não existe nenhum relatório com premissas/projeções extraídas na base hoje, pra nenhum ticker — não só pros bancos/seguradoras da amostra pedida (BPAC11, ITUB4, BBDC4, BBAS3, BBSE3).**

### Por que a tabela está vazia (causa raiz, confirmada por leitura de código)

O pipeline que preenche `research_premissas` é **sob demanda (lazy)**, não em lote:

- `data/research/resumir.py:_gerar_resumo` só roda quando alguém pede o resumo de um item específico (via `obter_resumo` → `ia_cache.obter_resumo_com_cache`) — tipicamente quando um usuário abre aquele item na aba Research/Visão 360 na UI.
- `_gerar_resumo` grava em `research_premissas` (`store.salvar_premissas`) só se a extração achou pelo menos 1 campo real (tipo de documento, premissa, projeção, risco, preço-alvo ou recomendação) — nunca uma linha vazia.
- Com `resumos_ia_cache` mostrando **1 único resumo concluído** na história inteira do cache, fica claro que o fluxo de geração de resumo quase nunca foi efetivamente exercitado em produção — e o único caso real não extraiu nada estruturado.
- `research_itens` tem retenção de 5 dias (`apagar_itens_antigos`) — mesmo que um resumo tivesse sido gerado no passado para um item specific, a linha original já foi apagada; só sobreviveria em `research_premissas` (vazia) ou `resumos_ia_cache` (1 linha, sem dado estruturado).
- A via alternativa "pronta da fonte" (Genial `obter_recomendacoes()`, sem depender de LLM) teria como destino `research_recomendacoes_historico`, que **nunca foi criada em produção** (migração proposta, nunca aplicada) — e hoje a Genial nem tem itens ativos na tabela perecível.

Conclusão desta seção: o gap não é "as casas não publicam WACC" (ainda não dá pra confirmar/negar isso com dado real) — é que **a infraestrutura que extrai QUALQUER premissa/projeção/preço-alvo estruturado de um relatório real está, na prática, não-operacional em produção**, independente do que está sendo procurado (WACC, Ke, crescimento, margem, o que for).

## Item 2/3 do pedido — taxa de desconto explícita (WACC/Ke/custo de capital)

Com a tabela vazia, a busca por padrão de texto (`wacc`, `custo de capital`, `taxa de desconto`, `discount rate`, `cost of equity`, `ke`, `capm`) em `premissas`/`projecoes`/`titulo` de `research_premissas` retornou **0 ocorrências em 0 linhas varridas** — resultado vazio por ausência total de dado, não por ausência confirmada do padrão em relatórios reais.

Evidência adicional (independente do estado do banco) que reforça a hipótese original do Rodrigo ("relatórios de varejo raramente publicam WACC explícito"): o próprio schema de extração por IA (`_PROMPT_PREMISSAS_PROJECOES` em `data/research/resumir.py`) **não tem nenhum campo dedicado a taxa de desconto/WACC/Ke** — só `TIPO_DOCUMENTO`, `PREMISSAS` (texto livre, "hipóteses que sustentam a tese", com exemplos como "expansão de capacidade conclui em 2027"), `PROJECAO_RECEITA`, `PROJECAO_EBITDA_MARGEM`, `PROJECAO_LUCRO` e `RISCOS`. Mesmo que uma casa mencionasse Ke/WACC no texto bruto, a extração atual só capturaria isso por acidente dentro do campo livre `PREMISSAS` — o modelo nunca é instruído a procurar por isso especificamente. Não há, portanto, nem o pipeline de extração desenhado pra esse dado, nem dado nenhum extraído até agora pra confirmar se ele apareceria.

**Resposta à pergunta 2/3 do pedido:** zero tickers, zero casas, com taxa de desconto explícita disponível hoje — por ausência total de dado extraído (biblioteca permanente vazia), não por uma amostra negativa confirmada.

## Item 4 — engenharia reversa do Ke implícito via preço-alvo

Avaliação técnica da viabilidade, independente do estado atual do banco (pra responder "se a base estivesse populada, isso funcionaria?"):

Resolver Gordon (`P/VP = (ROE - g) / (Ke - g)`, ou equivalente em preço-alvo) para Ke exige, da MESMA casa, na MESMA publicação:
1. **Preço-alvo numérico** (`research_premissas.preco_alvo` — existe como coluna, mas nunca populado na prática, ver acima).
2. **Crescimento de longo prazo (g) assumido pela casa** — não existe como campo numérico em lugar nenhum do schema atual. `projecoes.receita`/`projecoes.lucro` são **texto livre** (ex: "crescimento de 12% a.a. nos próximos 3 anos"), preservados exatamente como a casa escreveu — `comparador.py` é explícito que isso **nunca é parseado pra um número/ano específico** (ver `_comparavel`/docstring do módulo, item sobre "premissa de moeda" e comparabilidade). Transformar esse texto num `g` numérico confiável exigiria um extrator novo, com todos os riscos de parsing ambíguo (horizonte diferente por casa, cenário base vs. otimista, taxa real vs. nominal).
3. **ROE usado pela casa** — o projeto já usa ROE real (yfinance), mas não necessariamente é o MESMO ROE que a casa assumiu no modelo dela (pode ser projetado, não o último reportado).

Mesmo supondo que a base estivesse cheia, essa reversão empilha pelo menos 3 hipóteses não verificáveis (qual g a casa realmente usou, se o preço-alvo veio de Gordon puro ou de um DCF multi-estágio mais complexo, se o ROE usado é o mesmo da CVM/yfinance) — exatamente o risco que o pedido original já sinalizava ("fabricação indireta de dado"). Even with 100% de cobertura de preço-alvo, a engenharia reversa teria confiabilidade baixa; com a cobertura real de 0%, não há nem o que tentar reverter.

**Resposta ao item 4:** tecnicamente possível em tese, mas (a) depende de dado que não existe hoje (preço-alvo + crescimento numérico por casa), e (b) mesmo se existisse, acumula hipóteses demais pra ser uma fonte confiável de Ke — fica mais perto de "aproximação arriscada" do que de "dado real cruzado", como o próprio pedido antecipou.

## Item 5 — cobertura prática

Com os números acima, a resposta é direta: **0 de qualquer universo de tickers tem cobertura suficiente hoje**, pra qualquer uma das duas abordagens (explícita ou implícita). Não é "poucos tickers de centenas" — é zero, porque o pré-requisito comum às duas (relatórios com dado estruturado extraído e persistido) está vazio.

## Recomendação

**Não perseguir a ideia agora, nesta forma.** Não porque ela seja ruim em princípio, mas porque ela está construída sobre uma premissa que hoje é falsa na prática: "o projeto já coleta premissas/projeções estruturadas das casas de research". Esse sistema existe como *schema* (desde 2026-10-30) mas está, na prática, inerte em produção — não por bug único, mas porque o disparo é lazy (só quando um usuário abre um item na UI) e isso quase nunca aconteceu.

Caminho recomendado, em ordem:

1. **Pré-requisito real, fora do escopo desta investigação**: decidir se vale a pena tornar a geração de resumo/premissas pró-ativa (ex: gerar resumo em lote pros itens tipo ACOES assim que coletados, não só sob demanda) — sem isso, `research_premissas` continuará vazia e qualquer ideia que dependa dela (não só esta) fica inviável. Essa é uma mudança de infraestrutura/custo (mais chamadas Groq), precisa de decisão explícita do Rodrigo antes de qualquer código.
2. **Mesmo com a tabela populada**, não há evidência (nem schema de extração) de que WACC/Ke explícito apareça nos relatórios reais das casas monitoradas hoje (Genial, XP, BTG, Monte Bravo, Nord, bancos internacionais via tradução) — research de varejo/sell-side tipicamente só expõe preço-alvo e recomendação, não a premissa interna de taxa de desconto. Adicionar um campo de extração dedicado (`TAXA_DESCONTO`) ao prompt custaria pouco (mesma chamada já feita), mas só vale a pena DEPOIS do item 1 — e mesmo assim, a expectativa realista é taxa de acerto baixa (relatórios que mencionam isso explicitamente são raros no research direcionado a varejo).
3. A engenharia reversa via preço-alvo (item 4) é a opção mais arriscada das duas e deveria ficar em último lugar na fila, se é que deve ser perseguida — exige parsing numérico confiável de crescimento em texto livre, que não existe hoje e introduz hipóteses demais por número final.
4. **Alternativa mais simples e já discutida na auditoria original (PR #415, opção 2)**: em vez de buscar um Ke externo "mais realista", reforçar a transparência do Ke via CAPM atual (explicitar quando o teto macro está definindo `g`, avisar quando Ke estiver muito acima do teto) — não resolve o número, mas não depende de nenhum dado que hoje não existe.

## Rastreabilidade

- Schema: `sql/research_premissas.sql`, `sql/research.sql`, `sql/ia_cache.sql`.
- Código lido: `data/research/store.py`, `data/research/resumir.py` (particularmente `_PROMPT_PREMISSAS_PROJECOES`, `_gerar_resumo`), `data/research/comparador.py`, `data/research/historico.py`, `data/research/genial.py`.
- Consulta real: Supabase de produção (projeto `rmxaqmmkuqcakpxtgmqx`), via `service_role` (`sb_secret_...`, ignora RLS), 2026-12-07 — tabelas `research_itens` (24.828 linhas), `research_premissas` (0 linhas), `resumos_ia_cache` (1 linha concluída de origem research), `research_itens_historico` (0 linhas), `research_recomendacoes_historico` (tabela inexistente). Nenhuma escrita foi feita; script de consulta temporário foi removido após o uso, nada foi commitado além deste documento.
- Contexto anterior: `docs/auditoria-pvp-gordon-bancos-20261207.md` (PR #415).

# Investigação: viabilidade de extração em LOTE (custo zero) para popular `research_premissas`

**Data:** 2026-12-07
**Escopo:** SÓ investigação — zero implementação de código. Nenhum script de lote foi criado/commitado; nenhuma chamada real à Groq foi feita nesta sessão.
**Gatilho:** continuação de `docs/investigacao-ke-via-research-20261207.md` (PR #416, ainda não mergeada) — achado anterior confirmado: `research_premissas` está vazia (0 linhas) em produção porque a extração por IA (`data/research/resumir.py`) só roda sob demanda (lazy, quando um usuário abre um item na UI), e isso só aconteceu efetivamente 1 vez na história do cache, apesar de `research_itens` ter 24.828 itens reais coletados.
**Restrição dura do pedido:** "se tiver custo eu não vou pagar" — só é viável se puder ser feito com certeza de custo zero real (sem gasto novo de API paga, sem credencial nova).

## Limitação de acesso nesta sessão (transparência, regra 6 do CLAUDE.md)

A investigação anterior (PR #416) rodou uma query real contra o Supabase de produção a partir de um ambiente com `.streamlit/secrets.toml`/variáveis de ambiente configuradas. **Este worktree isolado não tem essas credenciais** (nem `secrets.toml`, nem `SUPABASE_*`/`GROQ_API_KEY` no ambiente) — confirmado por busca no worktree e no ambiente do processo. Por isso, os números desta seção que dependeriam de uma contagem ao vivo (ex: quantos dos 24.828 itens são `tipo="ACOES"`) **não puderam ser medidos nesta sessão** e são tratados como estimativa, com o cálculo refeito por tipo de acesso de código em vez de contagem real. Isso não compromete a conclusão (ver seção final), porque a conclusão se sustenta mesmo no cenário mais favorável possível.

## 1. Provedor/modelo usado hoje — é o MESMO Groq do Comitê

Confirmado por leitura de código: `data/research/resumir.py` usa exclusivamente a Groq, via `config.obter_credenciais_groq()` (`config.py:628`) — **a mesma função** usada por:
- `data/news.py` (resumos de notícias, pré-gerados via `coletor_local.py`/GitHub Actions);
- `data/coordenador_central/fluxos.py` (síntese de IA do Comitê Noturno).

Não é uma chave/conta separada — é a **mesma credencial `GROQ_API_KEY`**, lida primeiro de variável de ambiente (tarefas externas, ex: GitHub Actions), com fallback para `st.secrets["groq"]["api_key"]` (Streamlit Cloud). Modelos usados (`config.py:553-564`):

- Principal: `openai/gpt-oss-20b` (`GROQ_MODELO_PADRAO`)
- Fallback (só tentado se o principal falhar/esgotar cota — mesma chave, modelo diferente): `openai/gpt-oss-120b` (`GROQ_MODELO_FALLBACK`)
- `reasoning_effort="low"`, `GROQ_MAX_TOKENS=900` (orçamento de saída do resumo narrativo)

**Consequência prática importante:** como as duas funções (`resumir_com_groq` do research e a síntese do Comitê) dependem da mesma credencial, **a cota diária da Groq já é compartilhada hoje** entre notícias pré-geradas + síntese do Comitê + (se ligado) extração de premissas do research. Não existe uma cota "dedicada" de 200k tokens/dia só para este novo uso — o espaço real disponível é o que sobrar depois do consumo já existente, que não foi medido nesta sessão (telemetria de uso real não está disponível aqui).

## 2. Confirmação: `GROQ_API_KEY` já existe como secret — nenhuma credencial nova necessária

`GROQ_API_KEY` já está configurada como secret do GitHub Actions e é referenciada em **3 workflows já em produção**:

```
.github/workflows/comite-noturno.yml:67:   GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}
.github/workflows/coletores-nuvem.yml:62:   GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}
.github/workflows/coletores-nuvem.yml:81:   GROQ_API_KEY: ${{ secrets.GROQ_API_KEY }}
.github/workflows/radar-morning-call.yml  (também referencia)
```

O comentário em `comite-noturno.yml:73` confirma a data: "`GROQ_API_KEY` ja' configurada desde 2026-11-14". Um lote de extração de premissas rodando via GitHub Actions (mesmo padrão do Comitê Noturno/coletores-nuvem) **reaproveitaria exatamente essa credencial já existente** — zero credencial nova a pedir ao Rodrigo.

## 3. Rate limits reais do tier gratuito da Groq (confirmado na documentação oficial, 2026-12-07)

Consulta direta a `console.groq.com/docs/rate-limits` (não por memória — número oficial atual):

| Modelo | RPM | RPD | TPM | TPD |
|---|---|---|---|---|
| `openai/gpt-oss-20b` (principal) | 30 | **1.000** | 8.000 | **200.000** |
| `openai/gpt-oss-120b` (fallback) | 30 | **1.000** | 8.000 | **200.000** |

Importante: a Groq aplica esses limites **por modelo**, não por conta (mesmo achado já documentado em `config.py:556-558`) — mas isso só ajuda de verdade se o lote **deliberadamente alternar** entre os dois modelos (round-robin), o que o código atual **não faz**: hoje o fallback só é chamado quando o principal falha (`_chamar_groq_com_fallback`), nunca como canal paralelo de throughput. Fazer round-robin de propósito seria uma mudança de código nova (fora do escopo desta investigação).

Confirmado também: **excesso de cota nunca gera cobrança automática.** A documentação oficial diz literalmente que exceder o limite devolve `HTTP 429 Too Many Requests` — sem menção a billing automático. Faturamento só começa se alguém **manualmente** vincular um cartão/fazer upgrade do plano — uma ação humana explícita, nunca algo que um script de lote dispararia por si só.

## 4. Custo real por item (tokens e nº de chamadas) — medido no prompt de verdade

Para popular `research_premissas` com conteúdo útil (premissas/projeções, não só o resumo narrativo), o código exige **3 chamadas Groq por item**, só para `tipo == "ACOES"` (ver `resumir_com_groq`/`_gerar_resumo` em `resumir.py:804-818`):

1. **Resumo narrativo** (`_PROMPT_SISTEMA`, sempre roda) — system prompt medido direto do código: **~2.687 tokens** (+ ~120 tokens do foco `_FOCO_POR_TIPO["ACOES"]`) + texto do relatório (até 12.000 chars / ~3.636 tokens, `_LIMITE_TEXTO_DIRETO`) + saída até 900 tokens (`GROQ_MAX_TOKENS`).
2. **Dados estruturados** (preço-alvo/recomendação, `_PROMPT_DADOS_ESTRUTURADOS`) — system **~290 tokens** + o MESMO texto reenviado por completo (não há cache/reuso entre chamadas — é uma nova requisição HTTP) + saída até 60 tokens.
3. **Premissas/projeções** (`_PROMPT_PREMISSAS_PROJECOES`) — system **~550 tokens** + o MESMO texto de novo + saída até 300 tokens.

Somando com o texto no limite de 12.000 chars (pior caso realista, sem chunking): **~15.900 tokens / item / 3 requisições**. Com um relatório mais curto (~4.000 chars, comum em notas de equity): **~8.600 tokens / item**. Documentos acima de 12.000 chars (ex: Morning Call/Live) passam primeiro por `_condensar_texto_longo` — chunks de 10.000 chars, 1 chamada extra por chunk — mas esses são tipicamente `tipo=LIVE`, que **não dispara** as chamadas 2 e 3 (só ACOES dispara, ver `_TIPOS_COM_DADOS_ESTRUTURADOS = {"ACOES"}`).

Itens que não são `ACOES` nem `LIVE` custam só a chamada 1 (resumo) e **nunca alimentam `research_premissas`** (`tem_estrutura_acoes` fica `False` e `tipo != "LIVE"`, ver `_gerar_resumo:883`) — processá-los em lote não ajuda o objetivo de popular a biblioteca de premissas, então o lote deveria **filtrar por `tipo == "ACOES"`** desde o início.

## 5. Quantos itens cabem no tier gratuito por dia?

O limite que trava primeiro **não é o RPD (1.000 req/dia)** — é o **TPD (200.000 tokens/dia/modelo)**:

- Por RPD: 1.000 req ÷ 3 req/item ≈ **333 itens/dia** (parece folgado)
- Por TPD: 200.000 tokens ÷ (8.600 a 15.900 tokens/item) ≈ **entre 12 e 23 itens ACOES/dia**, usando só a cota do modelo principal

O TPD é ~15-25x mais restritivo que o RPD neste caso — é ele que define o teto real, não o número de chamadas.

Há ainda um detalhe de ritmo: o TPM (8.000 tokens/minuto) é quase todo consumido por **uma única chamada 1** de um documento no limite de 12.000 chars (~7.360 tokens) — ou seja, as 3 chamadas de 1 item não podem ser disparadas em sequência imediata sem risco de 429 por TPM; precisam de pequeno espaçamento (ex: 1 chamada a cada 30-60s). Isso não reduz o teto diário (TPD continua sendo o limite real), só define o ritmo mínimo de execução — compatível com um job tipo cron a cada N minutos, no mesmo padrão já usado por `jobs/comite_noturno.py` e `pregerar_resumos_news`.

**Com os dois modelos usados deliberadamente em round-robin (mudança de código fora do escopo desta investigação), o teto dobraria para ~24-46 itens/dia.** Sem essa mudança, o teto real hoje é de ~12 a 23 itens ACOES/dia.

## 6. O texto completo do relatório NÃO está armazenado — precisa rebaixar ao vivo

Confirmado por docstring explícita em `data/research/store.py:1-5`: "**nunca o texto completo do relatorio original**" é gravado — nem em `research_itens`, nem em `research_premissas` (reforçado em `sql/research_premissas.sql:10-11`), nem no cache (`data/ia_cache.py`). O texto só existe **em memória**, durante a janela de uma chamada a `obter_texto_relatorio(link)` → resumo → descarte (ver comentário em `resumir.py:832-834`: "a UNICA janela em que `texto` ainda existe em memoria").

**Consequência direta para o lote:** "processar os relatórios já coletados" não significa ler uma coluna de texto do banco — significa **rebaixar ao vivo, de novo, a página/PDF original de cada um dos 24.828 links**, exatamente como o fluxo sob-demanda já faz (`obter_texto_relatorio`, via `curl_cffi` impersonando Chrome para contornar WAF). Isso é viável porque `research_itens` tem retenção de só 5 dias (`RETENCAO_DIAS=5`, `store.py:12`) — os 24.828 itens de hoje são recentes, os links ainda devem estar no ar. Mas é uma dependência adicional de disponibilidade (link pode já ter saído do ar, exigir login mudado, PDF trocado etc.) que não existe se o texto já estivesse persistido — o código já trata esses casos como falha graciosa (`motivo_indisponivel`), nunca quebra o lote inteiro.

## 7. O gargalo estrutural real: TTL de 5 dias vs. throughput de ~15 itens/dia

Este é o achado mais importante da investigação, e o que realmente decide a resposta:

- `research_itens` tem 24.828 linhas **agora**, com retenção de 5 dias — ou seja, a uma taxa média de reposição de **~4.966 itens novos/dia** (todos os tipos, não só ACOES).
- Mesmo sem saber a fração exata de `tipo="ACOES"` (não medida nesta sessão — ver limitação no topo), é razoável assumir que seja uma fração relevante do total (a maioria dos coletores de bancos/casas marca `"ACOES" if tickers else "MACRO"` — ver `bankofamerica.py:107`, `btg.py:156`, `citi.py:131`, `goldman_sachs.py:141`, `jpmorgan.py:133`, `jefferies.py:124`, `morgan_stanley.py:117`, `ubs_insights.py:175`, `nord.py:137` sempre ACOES). Mesmo num cenário conservador de 20-30% ACOES, isso é **~1.000 a 1.500 itens ACOES novos por dia**.
- Capacidade de processamento no tier gratuito: **~12 a 23 itens ACOES/dia** (seção 5).

Ou seja, a capacidade de processamento é **≈1-2% do volume que chega por dia**. Isso significa duas coisas, não uma:

1. **Não dá pra fazer de uma vez** ("lote único" disparado hoje processando os 24.828 — ou mesmo só a fatia ACOES, provavelmente alguns milhares — bateria no teto de TPD já nos primeiros ~15-20 itens do primeiro dia, e o resto ficaria pendente).
2. **Mesmo gradual/contínuo, nunca vai "zerar a fila".** O volume que chega todo dia é ~50-100x maior que a capacidade de processamento gratuita. Enquanto o lote throttled processa os itens de hoje (devagar), a janela de 5 dias já evicta os itens mais antigos que nem chegaram a ser processados — a fila SEMPRE anda mais rápido do que o processamento. `research_premissas` nunca vai cobrir "os 24.828 relatórios" — ela vai acumular uma **amostra pequena e contínua** (algumas centenas a baixo-milhares por mês, dependendo de qual critério de priorização for usado), crescendo para sempre sem nunca alcançar 100% de cobertura, mas de forma sustentável e com custo zero garantido.

## 8. Riscos operacionais

- **Rate-limit (429) da Groq**: tratado graciosamente pelo código já existente (`_chamar_groq` retorna `motivo="cota"`, nunca lança exc(Fonte); `_chamar_groq_com_fallback` tenta o modelo de fallback 1x antes de desistir) — um lote mal-calibrado simplesmente vai "travar" em 429 e marcar os itens restantes como indisponíveis pro resto do dia, sem quebrar nada e sem gerar custo. O risco é desperdício de execução, não custo.
- **Disponibilidade dos links originais**: ver seção 6 — alguns itens podem já não ser mais acessíveis publicamente (paywall mudou, PDF removido). Isso é uma perda de cobertura, não um risco de custo.
- **Cota compartilhada com outras features**: a mesma `GROQ_API_KEY`/modelo já é usada por notícias pré-geradas e pela síntese do Comitê — rodar o lote de premissas nos mesmos horários pode fazer uma feature "roubar" cota da outra (ambas competem pelo mesmo TPD de 200k). Mitigação natural: rodar em horário diferente (ex: madrugada, como o Comitê) e manter um teto baixo e explícito por execução (mesmo padrão de `_MAX_RESUMOS_POR_EXECUCAO=25` em `news.py` e `MAX_SINTESES_IA_COMITE_POR_NOITE_PADRAO=20`).
- **Efeito cascata no RAG (Gemini embeddings)**: `data/research/embeddings.py:indexar_pendentes(limite=30)` já roda agendado (`coletores-nuvem.yml`) e indexa automaticamente qualquer linha NOVA de `research_premissas` via embeddings da Gemini — ou seja, popular `research_premissas` em lote vai **automaticamente gerar chamadas à API de embeddings da Gemini também** (feature já existente, não uma nova integração). Confirmado: `gemini-embedding-001` também é gratuito até 1.000 req/dia / 100 RPM / 30k TPM, sem cobrança automática — billing da Gemini só começa se alguém vincular manualmente uma conta de faturamento ao projeto Google Cloud (mesmo princípio de segurança da Groq: sem ação humana explícita de upgrade, não há cobrança). `GEMINI_API_KEY` já está configurada nos mesmos workflows (`comite-noturno.yml`, `coletores-nuvem.yml`) — também sem credencial nova. Como o job de indexação já é limitado a 30/execução, ele nunca viraria o gargalo (o gargalo é sempre a extração via Groq, que processa muito menos que 30/dia).
- **Custo "escondido" de armazenamento**: `research_premissas` é só texto curto + jsonb pequeno; mesmo com milhares de linhas acumuladas ao longo de meses, o volume (poucas dezenas de MB) é irrelevante para os limites do plano gratuito do Supabase já usado pelo projeto.
- **Nenhum provedor pago entra no caminho** em nenhum cenário descrito aqui, contanto que ninguém vincule cartão/faça upgrade manual na Groq ou na Gemini.

## Viabilidade de custo zero — conclusão

**Sim, dá para rodar com certeza de custo zero real — mas só na versão gradual/throttled, nunca como "lote único" processando os 24.828 itens (ou sua fatia ACOES) de uma vez.**

- **Lote único hoje, tentando processar tudo:** NÃO é viável nem a custo zero nem de forma alguma — bateria no teto diário de tokens (TPD) da Groq já nos primeiros ~12-23 itens processados, e o resto ficaria sem processar (não cobra nada, só não termina — os itens restantes voltam "indisponível" e teriam que esperar o dia seguinte, perpetuamente, nunca alcançando os 24.828).
- **Versão gradual/contínua (job agendado, mesmo padrão do Comitê Noturno/`pregerar_resumos_news`), filtrando só `tipo=="ACOES"`, com um teto explícito por execução (ex: 10-15 itens):** viável a custo zero garantido, usando credenciais já existentes (`GROQ_API_KEY`, e em cascata `GEMINI_API_KEY` para o RAG), sem mudança de infraestrutura além de um novo job/step de workflow.
- **Mas mesmo essa versão gradual nunca vai "popular a biblioteca com os relatórios já coletados" no sentido de cobrir os 24.828** — o volume de itens novos chegando por dia (~5.000 no total, provavelmente ~1.000-1.500 do tipo ACOES) é umas 50-100x maior que a capacidade de processamento gratuita (~12-23/dia). `research_premissas` vai crescer como uma **amostra parcial e contínua**, nunca como um backfill completo do estoque atual — e qualquer item não processado dentro da janela de 5 dias é evictado de `research_itens` antes de ser alcançado pela fila.

**O que de fato cabe no gratuito, se o Rodrigo quiser seguir adiante:**
1. Job incremental diário/noturno (reaproveitando o cron do Comitê ou um novo, mesma credencial), processando um teto pequeno (10-15) de itens `tipo=="ACOES"` por execução — nunca tentando "pegar tudo".
2. Priorizar por relevância em vez de ordem de chegada (ex: só tickers do universo IBrA que o Comitê/Valuation já cobre, ou só os bancos/seguradoras do caso original de Ke) — isso aumenta a chance de a amostra pequena coletada ser efetivamente útil pro caso de uso (CAPM/Ke), em vez de uma amostra aleatória do volume total.
3. Aceitar, como premissa de produto, que a biblioteca será sempre parcial — útil para enriquecer casos específicos (ex: ver se ALGUM banco citou WACC/Ke explícito), não para virar uma fonte de cobertura completa do research coletado.

## Rastreabilidade

- Código lido: `data/research/resumir.py` (prompts medidos diretamente do código-fonte), `data/research/store.py`, `data/research/classificacao.py` (confirmado: cruzamento de tickers é parsing local, não chamada de IA), `data/research/qualidade.py` (gate de fidelidade, confirmado local/sem IA), `data/research/embeddings.py`, `data/ia_cache.py`, `config.py` (`obter_credenciais_groq`, `obter_modelo_groq_fallback`, seção do Comitê), `data/news.py` (`pregerar_resumos_news`, `_MAX_RESUMOS_POR_EXECUCAO=25`), `data/research/bankofamerica.py`, `btg.py`, `citi.py`, `goldman_sachs.py`, `jpmorgan.py`, `jefferies.py`, `morgan_stanley.py`, `ubs_insights.py`, `nord.py`, `dbresearch.py`, `montebravo.py`, `genial.py`, `genial_lives.py` (campo `tipo`).
- Schema: `sql/research_premissas.sql` (confirma texto completo nunca persistido).
- Workflows: `.github/workflows/comite-noturno.yml`, `.github/workflows/coletores-nuvem.yml` (confirmam `GROQ_API_KEY`/`GEMINI_API_KEY` já configuradas desde 2026-11-14, sem credencial nova necessária).
- Documentação oficial consultada (2026-12-07): `console.groq.com/docs/rate-limits` (tabela de limites free tier: RPM 30, RPD 1.000, TPM 8.000, TPD 200.000 para `openai/gpt-oss-20b` e `openai/gpt-oss-120b`; confirmação de que exceder o limite só retorna HTTP 429, nunca cobra automaticamente) e pesquisa equivalente para `gemini-embedding-001` (RPD 1.000, RPM 100, TPM 30.000, gratuito até ativação manual de billing).
- Contagens de produção (24.828 itens em `research_itens`, 0 em `research_premissas`) reaproveitadas de `docs/investigacao-ke-via-research-20261207.md` (PR #416) — **não foram re-medidas nesta sessão** por falta de credencial Supabase neste worktree isolado (ver seção de limitação no topo). A fração exata de `tipo="ACOES"` dentre os 24.828 não foi medida em nenhuma das duas sessões — é a lacuna mais concreta que falta fechar antes de qualquer decisão final (uma única query `SELECT tipo, count(*) FROM research_itens GROUP BY tipo` resolveria isso).

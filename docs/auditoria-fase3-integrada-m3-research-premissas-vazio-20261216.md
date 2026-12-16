# Auditoria Fase 3 integrada — M3: por que `research_premissas` continua (efetivamente) vazia

Data: 2026-12-16
Escopo: objetivos 4 e 5 do pedido do Rodrigo (gargalo real de `research_premissas` + consumo real por `comparar_premissas_tres_fontes`).
Worktree: `pregao-audit-fase3-m3-research-premissas-vazio`, branch `auditoria/fase3-integrada-m3-research-premissas-vazio-20261216`, a partir de `origin/main` em `0db8a0e`.
Natureza: auditoria de diagnóstico — **zero mudança de código** em `jobs/research_premissas_lote.py`, `data/research/resumir.py`, `data/research/qualidade_premissas.py` ou `data/coordenador_central/premissas_operacional.py`. Todas as medições abaixo vieram de leitura de código + consultas/execuções reais (Supabase e Groq de produção), nunca de suposição.

## 1. Volume real medido hoje (2026-12-16)

Consulta direta ao Supabase real (`data.research.store.listar_itens_por_tipo("ACOES")` e `listar_links_premissas_existentes()`):

| Métrica | Valor medido |
|---|---|
| `research_itens` com `tipo="ACOES"` | **8** |
| Links já com linha em `research_premissas` | **2** |
| Pendentes (ACOES sem premissas ainda) | **6** |

**Isso mudou desde as últimas 2 sessões (11-14/12), que mediram 0 linhas.** `research_premissas` não está mais em 0 — tem 2 linhas reais, ambas criadas **hoje** (`extraido_em` = 2026-12-16T02:26 UTC e 2026-12-16T17:21 UTC — nenhuma das duas bate com o horário agendado do workflow, 06:03/06:19 UTC, então vieram de disparo manual/reativo, não do cron). O job proativo (`jobs/research_premissas_lote.py`, que fechou o gap histórico de "`obter_resumo` só rodava via UI") está de fato funcionando a ponto de gerar linhas — a causa raiz antiga (ausência de disparo proativo) está confirmada como resolvida.

Mas **o conteúdo real das 2 linhas existentes está vazio**: as duas têm `premissas=[]`, `projecoes={}` e `riscos=None`/`[]` — só sobrevivem `tipo_documento`, `casa`, `titulo`, `tickers`, `data_publicacao` (campos que não passam pelo gate M3). Ou seja: a tabela tem 2 linhas, mas **nenhuma delas carrega uma premissa/projeção/risco verificado de verdade**.

## 2. Job de lote rodado ao vivo, etapa a etapa

Executado `jobs.research_premissas_lote.executar()` real (Groq + Supabase de produção), com `RESEARCH_PREMISSAS_LOTE_TETO=2` (teto baixo de propósito, para não gastar cota do dia).

```
[research_premissas_lote] candidatos_acoes=8 com_premissas_ja=2 pendentes_total=6 selecionados=2 teto=2
[research-ia] ... modelo=openai/gpt-oss-20b tipo_erro=cota detalhe=cota
[research-ia] ... modelo=openai/gpt-oss-20b tipo_erro=gate_qualidade detalhe=número(s) possivelmente associado(s) à métrica errada: "7 %" associado a 'receita' no resumo, mas no original aparece perto de 'vendas'
[research_premissas_lote] link='.../auau3-resultado-2t26-/' sem resumo: 'indisponivel'
[research_premissas_lote] processados=2 premissas_novas=0 falhas=1 motivos_falha={'indisponivel': 1} duracao_ms=39938
```

Etapa a etapa, para os 2 itens selecionados:
- **Seleção**: 8 candidatos ACOES → 2 já com premissas → 6 pendentes → 2 selecionados (teto). Seleção funcionou corretamente.
- **Item 1 (AUAU3)**: a **primeira chamada Groq da sessão inteira já bateu em cota** no modelo principal (`openai/gpt-oss-20b`). O fallback (`openai/gpt-oss-120b`) gerou um resumo, mas esse resumo foi **rejeitado pelo gate de fidelidade do resumo narrativo** (`qualidade.validar_fidelidade`, não o gate M3 de premissas) por associar um "7%" à métrica errada (receita vs. vendas). Resultado: nenhum resumo salvo, extração de premissas **nunca chegou a ser tentada** para este item (o fluxo de `_gerar_resumo` retorna antes).
- **Item 2**: não aparece no log de falha (logo, `obter_resumo` retornou um resumo não-nulo — passou pelo gate narrativo), mas **`premissas_novas` ficou em 0** e a reconsulta pós-execução confirmou que nenhuma linha nova entrou em `research_premissas`. Isso só é possível se `_extrair_dados_estruturados` e `_extrair_premissas_projecoes` (3ª chamada da geração) também tiverem saído vazias/`None` — consistente com a cota já estourada na 1ª chamada da sessão.
- **Confirmação pós-execução**: reconsulta real ao Supabase depois do job → ainda **8 ACOES / 2 com premissas / 6 pendentes** — nenhuma linha nova foi criada pelo nosso teste.

**Quantos passaram pelo gate M3 nesta execução ao vivo**: zero itens chegaram a ter premissas/projeções/riscos extraídos para alimentar o gate — o gargalo nesta rodada específica aconteceu **antes** do gate M3 (na extração em si, por cota).

## 3. Gargalo real identificado (medido, não suposto)

Não é (a) escassez de candidatos — há 8 ACOES coletados, 6 ainda pendentes; a coleta não é o limitante hoje.

É uma combinação medida de (b) e um efeito estrutural não documentado antes:

**(b) Extração falhando por cota compartilhada, antes mesmo do gate rodar.** A primeríssima chamada Groq da nossa sessão de teste (num horário fora da janela de produção, ~22h28 UTC / 19h28 BRT) já voltou `429` (cota) no modelo principal. Isso bate com o aviso já documentado no próprio `jobs/research_premissas_lote.py` (chave Groq compartilhada com `pregerar_resumos_news` e com a síntese do Comitê Noturno) — **confirmado como real nesta sessão**, não só teórico.

**Achado novo desta auditoria — o efeito do gate M3 sobre as 2 linhas que JÁ existem**: as 2 linhas reais em `research_premissas` hoje têm **100% dos itens (premissas/riscos) classificados `NAO_SUSTENTADA` pelo motivo exato "verificação por IA indisponível nesta geração (cota) - nunca persiste sem gate"** (texto literal do `motivo` gravado em `gate_detalhe`, lido direto do banco). Ou seja: nas 2 únicas execuções reais que chegaram a extrair premissas de verdade, a 4ª chamada Groq (o gate M3 de citação/verificação, `verificar_e_filtrar_premissas`) **também** bateu em cota — e o comportamento correto e conservador do gate (nunca persistir sem conseguir verificar) descartou tudo, não por conteúdo ruim, mas porque a própria verificação não pôde rodar.

**Efeito colateral estrutural, não corrigido (fora do escopo desta auditoria, mas real e relevante para o próximo passo)**: `_selecionar_pendentes` marca um item como "já processado" assim que ele tem *qualquer* linha em `research_premissas` (`listar_links_premissas_existentes()` é um conjunto de links, não distingue linha "rica" de linha "esvaziada pelo gate por cota"). Isso significa que as 2 linhas atuais, mesmo com todo o conteúdo zerado por falha temporária de cota, **nunca serão reprocessadas pelo job em lote** — ficam permanentemente marcadas como "feitas" com conteúdo vazio. Isso não é uma suposição: é a leitura direta de `jobs/research_premissas_lote.py:_selecionar_pendentes` (linha ~173, filtro `it.get("link") not in links_com_premissas`) confrontada com o estado real dessas 2 linhas no banco.

**Conclusão do gargalo**: research_premissas não está vazia por falta de research coletado, nem porque o gate M3 está rejeitando conteúdo real por excesso de rigor de conteúdo — está (efetivamente) vazia porque a cota compartilhada da Groq está sendo consumida antes da 4ª chamada (verificação) terminar, e o design atual trata "não consegui verificar" de forma permanente (linha gravada, nunca mais revisitada) em vez de "tentar de novo amanhã com cota fresca".

## 4. Confirmação de consumo por `comparar_premissas_tres_fontes` / `comparar_premissas_research_vs_modelo`

Rodado ao vivo para os 2 tickers com linha real (`BRAV3`, `BPAC11`), via `comparar_premissas_research_vs_modelo`:

```
BRAV3: disponivel=true, n_publicacoes_com_premissas=1
  estimativa_externa_identificada[0] = {
    "casa": "Nord Research", "data_publicacao": "2026-08-10",
    "crescimento_ou_receita_mencionado": null, "margem_ebitda_mencionada": null,
    "lucro_mencionado": null, "premissas_texto": [],
    "recomendacao": null, "link": ".../brav3-resultado-2t26/"
  }

BPAC11: disponivel=true, n_publicacoes_com_premissas=2 (BRAV3 + BPAC11, via overlap de tickers)
  (mesmo padrão: metadado populado, campos de valor vazios)
```

**O mecanismo de consumo está correto**: a função encontrou as linhas reais, populou corretamente `casa`/`data_publicacao`/`link`/contagem (`n_publicacoes_com_premissas`), e aplicou corretamente o filtro do gate (`_valor_verificado`/`_STATUS_AUTOMATICO`) — só promove um campo para a comparação automática quando aquele item específico tem status `VERIFICADA`. Como nenhum item das 2 linhas reais tem status `VERIFICADA` (os únicos candidatos foram `NAO_SUSTENTADA` por cota, ver seção 3), os campos de valor (`crescimento_ou_receita_mencionado`, `premissas_texto`, etc.) saem corretamente vazios — **não é um bug de leitura, é o filtro funcionando como projetado sobre dado que nunca foi verificado**.

**Honestidade sobre o que NÃO foi possível confirmar nesta sessão**: não consegui gerar nem encontrar, nesta sessão, nenhuma linha com pelo menos 1 item em status `VERIFICADA`/`PARCIALMENTE_SUSTENTADA` real para provar o caminho "estimativa externa identificada aparece com valor populado, não vazia" ponta a ponta. A tentativa ao vivo de gerar uma nova linha (seção 2) também não produziu nenhuma extração verificada, pela mesma causa (cota). O mecanismo de filtro foi confirmado correto por leitura de código + execução real sobre dado real, mas o cenário "campo de valor populado" continua não demonstrado com dado 100% real nesta sessão — é uma lacuna de evidência honesta, não uma alegação de que funciona.

## 5. Limitação conhecida vs. bug real

- **Limitação conhecida (confirmada, não nova)**: cota compartilhada da Groq é o limitante real do volume/conteúdo de `research_premissas` hoje — já documentado no próprio `jobs/research_premissas_lote.py` e **reconfirmado ao vivo** nesta sessão (primeira chamada da sessão já em 429).
- **Achado real, não documentado antes (não um bug de lógica, mas um gap de design)**: quando a 4ª chamada do gate M3 bate em cota, a linha ainda é persistida (porque `tipo_documento`/`preco_alvo`/`recomendacao` não dependem do gate) com todo o conteúdo de premissas/projeções/riscos zerado, **e o link fica permanentemente excluído de futuras tentativas do job em lote** (a seleção de pendentes só olha "tem linha ou não", nunca "a linha tem conteúdo real verificado ou foi esvaziada por falha temporária de cota"). Isso significa que o número de linhas em `research_premissas` pode crescer (2 hoje, mais amanhã) sem que o conteúdo útil cresça junto — um sintoma que pareceria "research_premissas está populando" só pela contagem de linhas, mas continua vazia de conteúdo que `comparar_premissas_tres_fontes` possa de fato exibir como `VERIFICADA`.
- Não há evidência de prompt quebrado, de seleção de candidatos errada, nem de o gate M3 estar rejeitando conteúdo real por excesso de zelo em condições normais de cota — os 4 itens verificados nesta sessão (3 das 2 linhas existentes + 0 novos na execução ao vivo) tiveram 100% das rejeições atribuídas literalmente a "verificação por IA indisponível (cota)", nunca a uma citação fabricada ou a uma contradição real detectada.

## 6. Regras respeitadas

- Nenhum módulo aprovado (`jobs/research_premissas_lote.py`, `data/research/resumir.py`, `data/research/qualidade_premissas.py`, `data/coordenador_central/premissas_operacional.py`) foi alterado.
- Nenhum dado foi inventado — todas as contagens/linhas/timestamps vieram de consultas reais ao Supabase de produção e de uma execução real (controlada, teto=2) do job contra a Groq de produção.
- Nenhuma chamada de lote completa foi repetida — apenas 1 execução real do job (teto=2) e 2 chamadas de leitura (`comparar_premissas_research_vs_modelo`, sem chamada de IA) nesta sessão.

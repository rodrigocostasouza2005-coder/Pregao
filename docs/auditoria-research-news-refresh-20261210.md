# Auditoria (refresh) — Research, Casas de Análise e News (2026-12-10)

**Missão:** SÓ AUDITORIA, ZERO CÓDIGO NOVO. Reconfirmar/atualizar o que já estava documentado em
`docs/auditoria-research-news-20261201.md` e `docs/auditoria-expansao-cobertura-research-20261203.md`,
focando no que mudou desde então (coletor novo `ubs_insights.py`, migration `research_itens_historico`,
status real de Genial/BTG) e cobrindo os gates de `data/news.py`. Regra 7 do `CLAUDE.md` seguida: nada
já confirmado nos dois documentos acima foi reauditado do zero — só o delta.

**Diferencial real desta rodada:** diferente das duas auditorias anteriores (sem credencial), este
worktree recebeu `.streamlit/secrets.toml` real (Supabase `service_role` + Groq) — toda evidência de
produção abaixo vem de consulta direta ao banco real (projeto `rmxaqmmkuqcakpxtgmqx`), não de inferência.
Nenhuma escrita foi feita no banco; todas as consultas foram `select`.

---

## 1. ACHADO CRÍTICO — BTG Pactual Research, documentada como "a casa que funciona de verdade", está bloqueada há 9 dias e já perdeu todo o histórico visível por retenção

A auditoria de 2026-12-01 testou BTG com rede real e confirmou 39 itens coletados (seção 1.3 daquele
doc) — na época, a única casa (das 29 cadastradas) com coleta 100% funcional e sem ressalva. Hoje:

- **Teste direto, agora:** `btg.obter_relatorios()` devolveu `None`; `motivo_ultima_falha()` =
  `"todas as 4 paginas falladas; ultima: pagina 4: HTTP 403"`. Reproduzido também com `requests` puro
  contra `FILTER_URL` (4/4 tentativas, sempre `403 Access Denied`, página de erro clássica Akamai —
  `https://errors.edgesuite.net/...`, mesma família de bloqueio de borda já documentada para
  Genial/XP).
- **Produção confirma, não é só este ambiente:** `coletores_status` (tabela real) tem a linha
  `BTG Pactual Research`: `ultimo_sucesso_em = 2026-12-01T11:44:40` (bate exatamente com o teste da
  auditoria anterior), `ultima_tentativa_em = 2026-12-10T11:15:59` (hoje, pelo cron de produção) com
  `execucao_ok = False` e o mesmo erro HTTP 403. **9 dias corridos sem nenhum sucesso** —
  `total_sucessos: 52`/`total_falhas: 19` em 71 tentativas históricas, ou seja, a casa tinha um
  histórico majoritariamente saudável até a falha atual, que não é um soluço isolado.
- **Consequência real no dado:** `research_itens` (produção) tem **0 linhas** com
  `casa = 'BTG Pactual Research'` neste momento (confirmado via `count='exact'`). `store.py` apaga
  itens com mais de `RETENCAO_DIAS = 5` (`apagar_itens_antigos`, chamado a cada ciclo de coleta) — como
  o último sucesso foi há 9 dias, tudo que a BTG já tinha coletado foi legitimamente limpo pela própria
  retenção. **A aba RESEARCH está mostrando, hoje, zero itens da BTG** — não por bug de leitura, mas
  porque não há mais nenhum item BTG no banco para ler.
- **Cenário de falha concreto:** Rodrigo abre RESEARCH RADAR esperando ver o que a BTG publicou essa
  semana (documentado como a fonte mais confiável) e não vê nenhum item dela — sem nenhum aviso
  destacado na própria aba (ver achado #2 abaixo sobre por que o indicador de transparência também
  falha em sinalizar isso).
- Classificação em `saude_dados.classificar_estado`: o erro contém `"403"` (está em
  `_TERMOS_INDISPONIBILIDADE`, `data/saude_dados.py:62-65`), então vira corretamente
  `FONTE_INDISPONIVEL` (estado de alerta, `_ESTADOS_ALERTA`) — **a aba Saúde dos Dados classifica isso
  certo**; o problema não é a classificação em si, é que ninguém vê esse painel por padrão e o feed
  principal de research não repete o alerta.

**Severidade: CRÍTICO.** Perda total e silenciosa (do ponto de vista do feed principal) do conteúdo da
casa de research mais citada como confiável em duas auditorias anteriores, confirmada com evidência de
produção, não de ambiente de teste.

---

## 2. ACHADO ALTO — o indicador "última coleta" na aba RESEARCH regride para "nunca" depois que a retenção apaga os itens de uma casa bloqueada, confundindo "nunca funcionou" com "funcionou 52 vezes e parou há 9 dias"

`ui/research_tab.py:650-655` chama `ultimas_coletas_formatadas(casas_ativas)`
(`data/research/__init__.py:1153-1173`) — a própria docstring da função diz que ela existe
"especialmente" para mostrar quando a coleta pelo servidor está bloqueada e quem mantém os dados
frescos é outro mecanismo. Ela lê `store.ultima_coleta_em(casa["nome"])`, que consulta
`research_itens` (não `coletores_status`).

Testado agora, em produção:
```
store.ultima_coleta_em("BTG Pactual Research")  -> None
store.precisa_recoletar("BTG Pactual Research") -> True
```
Como `research_itens` não tem mais nenhuma linha da BTG (achado #1), `ultima_coleta_em` devolve `None`
e a linha de transparência no topo da aba RESEARCH mostra **"BTG Pactual Research: nunca"** — o mesmo
texto que apareceria se essa casa jamais tivesse coletado um item na vida. Isso é factualmente errado:
`coletores_status` (a fonte de verdade operacional) mostra 52 sucessos reais, o mais recente há 9 dias.

**Cenário de falha concreto:** o único sinal visível na própria aba RESEARCH (sem precisar abrir Saúde
dos Dados) passa a dizer "nunca" para uma fonte que historicamente funcionou bem — a pessoa lendo a
tela não tem como distinguir "essa fonte nunca existiu de verdade" de "essa fonte quebrou há pouco e os
dados antigos envelheceram". É exatamente o cenário que a função foi escrita para evitar (ver sua própria
docstring) e que falha quando a janela de retenção (5 dias) é menor que a duração do bloqueio atual
(9 dias e contando).

**Severidade: ALTO.** Não é perda de dado, é perda de sinalização — o indicador criado especificamente
para dar transparência sobre fonte bloqueada se torna indistinguível do caso "nunca existiu" justamente
no cenário (bloqueio prolongado) para o qual foi desenhado.

---

## 3. `data/research/ubs_insights.py` — coletor novo confirmado saudável, com evidência de produção

Confirmações desta rodada (complementando a leitura de código, que já estava completa na missão de
implementação):

- **Coleta real agora:** `ubs_insights.obter_relatorios()` devolveu 8 itens reais (12.05s), item mais
  recente de 2026-12-09 ("The appeal of fixed income in volatile markets"), nenhum erro.
- **robots.txt confirmado programaticamente** (não só por leitura manual do arquivo, como na
  investigação original): `permitido(SITEMAP_URL)` → `True`; `permitido()` para uma URL de artigo real
  → `True`. Mesmo mecanismo (`data/research/base.py:permitido`, `RobotFileParser`) usado por todos os
  outros coletores — nenhum tratamento especial/bypass.
- **`ativa_por_padrao=True`** confirmado em `data/research/__init__.py:743` e refletido corretamente em
  `web/contratos/casas_research.json` (ver seção 4).
- **Produção confirma dedup/persistência funcionando de ponta a ponta:** `research_itens` tem 3 linhas
  reais com `casa = 'UBS CIO Insights'` (datas 07, 08, 09/12), todas com `coletado_em` idêntico
  (`2026-12-10T11:16:40`) — a execução de hoje do coletor de produção (cron, ~11h16 UTC, enquanto esta
  auditoria rodava) persistiu 3 itens novos. `coletores_status` confirma: `execucao_ok=True`,
  `registros_novos=8`, `total_tentativas=9`/`total_sucessos=9` (**100% de sucesso desde o deploy em
  2026-12-04**, zero falhas).
- Os outros 5 itens da coleta ao vivo (04/12 a 07/12, já persistidos num ciclo anterior) não apareceram
  de novo na consulta porque `upsert(on_conflict="link")` não duplica — comportamento esperado, não
  testável diretamente nesta sessão sem forçar um conflito, mas consistente com `total_duplicidades: 0`
  no registro (ainda não houve ciclo de recoleta que re-enviasse um link já existente).

**Conclusão: nenhum problema encontrado.** O coletor está ativo, saudável, respeita robots.txt e está
gravando no banco de produção exatamente como desenhado.

---

## 4. `web/contratos/casas_research.json` — coerente com `CASAS`, sem casa fantasma nem omitida

Contagem feita por leitura direta (não suposição): `CASAS` em `data/research/__init__.py` tem 30
entradas; 13 têm `disponivel=True` (`genial_lives`, `btg`, `montebravo`, `nord`, `jpmorgan`,
`bankofamerica`, `morgan_stanley`, `citi`, `goldman_sachs`, `jefferies`, `dbresearch`, `levante`,
`ubs_insights`). `web/contratos/casas_research.json` tem exatamente essas 13 entradas, nem mais nem
menos, e cada campo (`id`, `nome`, `fonte`, `ativa_por_padrao`) bate literalmente com o texto declarado
em `CASAS` — incluindo o caso de `genial_lives` (`disponivel=True` mas `ativa_por_padrao=False`, única
casa "disponível mas inativa por padrão" da lista, presente no JSON com a flag correta). O diff pequeno
de 6 linhas identificado no pedido é exatamente a entrada nova da UBS — confirmado via
`git show efeba47 --stat` (`web/contratos/casas_research.json | 6 +`), sem nenhuma alteração não
relacionada. **Nenhuma incoerência encontrada.**

---

## 5. Genial Analisa / Genial (Lives) — reconfirmado, sem mudança de status

- **Genial Analisa:** testado agora com `curl_cffi` real (diferente das duas auditorias anteriores, que
  tiveram esse pacote quebrado no ambiente e usaram `requests` como substituto) — mesmo sintoma:
  `Operation timed out after 10007ms, 0 bytes received`, orçamento de tentativas esgotado. Em produção,
  `coletores_status` mostra `ultima_tentativa_em = 2026-11-13` (quase um mês atrás) com
  `total_tentativas=0` — consistente com a decisão já documentada de manter
  `COLETA_GENIAL_ATIVA=False`/`ativa_por_padrao=False`; o coletor de produção simplesmente não tenta
  mais essa casa, não é um bloqueio novo.
- **Genial (Lives):** `coletores_status` confirma saudável em produção —
  `execucao_ok=True`, sucesso hoje (`2026-12-10T11:15:57`), `total_sucessos=57`/`total_falhas=1` em 58
  tentativas (98%). Sem mudança desde a reativação de 2026-11-13.

---

## 6. `research_itens_historico` — migration FOI aplicada em produção desde a auditoria de 12-01; ainda sem consumidor, ainda 0 linhas

A auditoria de 2026-12-01 (sem acesso a Supabase) registrou essa tabela como "nunca aplicada em
produção; toda tentativa de versionar falha 100% das vezes, silenciosamente" (achado 2.1 daquele doc).
Isso **já não é verdade hoje** — mas a mudança não é desta rodada: `docs/investigacao-ke-via-research-20261207.md`
(missão de 2026-12-07, com acesso real de produção) já havia confirmado
`research_itens_historico` existe (0 linhas) e `research_recomendacoes_historico` continua inexistente
(`PGRST205`). Reconfirmado agora, 2026-12-10, com consulta direta:
```
research_itens_historico -> existe, 0 linhas
research_recomendacoes_historico -> não testada nesta rodada (já confirmada ausente em 12-07)
```
**Não é achado novo** (já estava em doc de 12-07, que esta auditoria não deveria reconfirmar do zero
segundo a regra 7 — citado aqui só porque está diretamente dentro do escopo pedido e o doc de 12-01,
que é uma das duas leituras-base desta missão, ainda descrevia o estado antigo). Como a tabela segue com
0 linhas, a causa é falta de evento de republicação com mudança de campo (`_CAMPOS_VERSAO`) desde que a
tabela passou a existir — não um novo bug de escrita. `ui/research_tab.py` continua sem nenhuma
referência a essa tabela (grep confirma) — segue sem consumidor.

---

## 7. Gates de `data/news.py` (`_validar_consistencia`) — confirmados ativos nos 3 caminhos, testados com casos reais

Confirmado por leitura (linhas 2898, 2947, 2967 de `data/news.py`, dentro de `_gerar_resumo_grupo`) que
os 3 caminhos de geração de resumo (texto completo de 1 fonte / fragmentos combinados de várias fontes /
só-manchetes) chamam `_validar_consistencia(resumo, titulo, texto_base)` com o `texto_base` apropriado a
cada caminho, e tratam uma reprovação exatamente como uma falha de fonte (nunca cacheia, tenta o próximo
fallback; se todos reprovarem, desiste honestamente com `resumo=None`).

Testado agora, função pura, com casos sintéticos (sem mock, chamando o código real):
- **Contradição de direção titulo×resumo:** título "cai", resumo "subiu" → `_validar_consistencia`
  retornou `"manchete indica 'queda' mas o resumo gerado indica 'alta'"` (bloqueou corretamente).
- **Causalidade sem evidência:** resumo atribuindo causa ("devido a pressão de investidores
  estrangeiros por recall trabalhista") sem nenhuma palavra em comum com o texto-base → retornou
  `"trecho causal sem base no texto/manchetes de origem: ..."` (bloqueou corretamente).
- **Caso consistente:** título e resumo alinhados, sem clausula causal órfã → retornou `None`
  (passou corretamente).

**Nenhuma regressão encontrada.** Os dois gates documentados em 2026-10-17/18 continuam ativos,
cobrindo os 3 caminhos, com comportamento correto em todos os 3 cenários testados.

---

## 8. Suíte de testes

```
py (venv compartilhado) -m pytest -q -k "research or news or ubs"
1091 passed, 2221 deselected em 176.53s
```
Nenhum teste novo escrito (auditoria pura). Nenhuma regressão.

---

## 9. Reconfirmações rápidas, sem mudança (não recontadas como achado novo)

- `ui/analises_tab.py:1980` ainda usa `historico_ticker("genial", ...)` em minúsculo — ainda sem
  correção (grep confirma hoje), ainda mascarado porque `research_recomendacoes_historico` continua
  inexistente (seção 6). Mesmo achado de 2026-11-26/12-01, 14 dias sem correção.
- `web/contratos/casas_research.json`/`CASAS`: coerentes (seção 4).

---

## 10. Limitações desta auditoria

- `research_recomendacoes_historico` não foi testada diretamente nesta sessão — reaproveitei a
  confirmação real e recente (3 dias antes) de `docs/investigacao-ke-via-research-20261207.md`, que
  tinha o mesmo tipo de acesso de produção que eu tenho agora. Não há indício de mudança desde então.
- A degradação da BTG (achados #1/#2) foi observada durante um ciclo real de coleta de produção que
  rodou concorrentemente a esta auditoria (cron por volta de 11h16-11h22 UTC, confirmado pelos
  `coletado_em`/`ultima_tentativa_em` idênticos entre UBS/CVM/BTG) — não fui eu quem disparou essa
  coleta; é o pipeline de produção de verdade, capturado em tempo real.
- Não testei login/paywall de nenhuma casa (regra do projeto). Não investiguei instituições fora do
  escopo já coberto pelas duas auditorias anteriores (XP, Itaú BBA etc. — sem mudança esperada e não
  reconfirmado aqui).
- `comparador.py` foi lido e seu desenho (baseado em `research_premissas`, não em `research_itens`) foi
  confirmado consistente com casas editoriais sem preço-alvo estruturado (UBS/JPM/GS/MS/Citi/BofA) —
  não testado ao vivo com um ticker real nesta rodada por já estar fora do delta específico pedido.

---

## Decisões que precisam do Rodrigo

1. **Urgente, operacional:** BTG Pactual Research está bloqueada (HTTP 403, Akamai) há 9 dias — não é
   algo que um agente possa corrigir via código (é bloqueio de borda do lado da BTG, mesma classe de
   problema que Genial/XP já têm). Vale decidir se abre chamado com a BTG ou aceita a degradação.
2. Avaliar se o indicador "última coleta" (achado #2) deveria usar `coletores_status.ultimo_sucesso_em`
   em vez de `research_itens` para não regredir para "nunca" quando a retenção apaga itens antigos de
   uma casa bloqueada — é uma mudança pequena e de baixo risco, mas é código, fora do escopo desta
   auditoria (zero código nesta passada).
3. Nenhuma ação pendente sobre UBS CIO Insights — está funcionando como projetado.

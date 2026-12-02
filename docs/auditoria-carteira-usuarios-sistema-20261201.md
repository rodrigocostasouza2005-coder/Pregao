# Auditoria — Carteira Recomendada, Posições, Admin/Usuários e Sistema (Frente F)

**Missão:** só auditoria + plano, zero código novo. Escopo: `data/carteira_recomendada.py`,
`jobs/carteira_recomendada_job.py`, `ui/carteira_recomendada_tab.py`, `data/posicoes.py`,
`data/admin_usuarios.py`, `ui/usuarios_tab.py`, `data/user_prefs.py`, `ui/sistema_tab.py`,
`auth.py`. Área sensível (dado de usuário/autenticação) — nenhuma escrita/alteração foi feita em
nenhum banco, real ou de teste; toda validação usou leitura de código + a suíte de testes
automatizada já existente (mocks, sem rede/Supabase real).

**Como este documento foi feito:** leitura completa dos 9 arquivos do escopo + dos módulos que
eles chamam diretamente (`data/radar.py:risco_carteira`, `data/supabase_client.py`,
`ui/workspace.py`, `app.py` nos pontos de autorização admin, `sql/posicoes.sql`,
`sql/schema.sql`), confirmação cruzada de quem chama cada função (`grep` de cada ponto de
entrada), e execução real da suíte de testes relevante (180 testes, todos passando, ver seção 5).
Nenhum dado real de produção foi lido ou escrito — este worktree não tem
`.streamlit/secrets.toml` (sem credencial Supabase configurada), então nem seria possível acessar
produção a partir daqui.

**Checagem de auditoria prévia (regra 7 do CLAUDE.md):** a branch/PR #254
(`carteiras-backoffice-auditoria-20261105`, mergeada) já auditou esta mesma área em 2026-11-06,
mas com escopo estreito — achou e corrigiu só `posicao_valida` (`data/posicoes.py`) não rejeitando
quantidade/preço infinito (`math.isfinite`), e confirmou leitura/estrutura do restante sem achado
adicional. **Esse ponto não foi reauditado aqui** (já corrigido e testado, ver
`tests/test_posicoes.py`). As PRs #367/#368 (auditoria completa 2026-11-26) também já confirmaram
que linhas duplicadas de `teste@example.com` em `user_prefs` são **esperadas por desenho** (PK em
`sub`, índice não-único em `email`) — não é bug, não reaberto aqui.

---

## Resumo executivo (achados por severidade)

Nenhum achado desta auditoria chega a "achado crítico de segurança" no sentido estrito pedido pela
missão (sem senha em texto puro, sem SQL injection — toda consulta usa o cliente Supabase
parametrizado, nunca string SQL montada à mão, sem falta de isolamento *hoje* entre usuários). O
achado mais relevante é uma **inconsistência real de correção de dado** na Carteira Recomendada
(item 1 abaixo), latente mas não hoje visível na UI.

| # | Achado | Severidade | Onde |
|---|---|---|---|
| 1 | `salvar_carteira()` nunca remove da tabela o ticker que sai da carteira recomendada — a tabela "snapshot vigente" na prática acumula para sempre | **MÉDIA-ALTA** (correção de dado, latente) | `data/carteira_recomendada.py` |
| 2 | Isolamento entre usuários depende 100% de filtro `.eq("sub", ...)` em cada função Python — RLS ativado mas sem policies (documentado e deliberado pelo projeto), zero defesa em profundidade do banco | **ESTRUTURAL, já documentado** — reafirmado aqui por ser área sensível | `data/posicoes.py`, `data/user_prefs.py`, `sql/posicoes.sql`, `sql/schema.sql` |
| 3 | Checagem de e-mail admin em `app.py`/`ui/usuarios_tab.py` compara sem normalizar case do lado da lista de `config.obter_emails_admin()` (só `data/admin_usuarios.py` normaliza os dois lados) | **BAIXA** (só pode travar admin legítimo, nunca liberar indevidamente) | `app.py`, `ui/usuarios_tab.py`, `config.py` |
| 4 | `salvar_posicao()` faz upsert que SUBSTITUI integralmente quantidade/preço médio; UI não avisa o usuário no momento do cadastro que uma 2ª compra do mesmo ticker precisa de média ponderada calculada manualmente | **BAIXA/UX** (perda silenciosa de dado anterior, não cálculo errado) | `data/posicoes.py`, `ui/radar_tab.py` |
| 5 | `auth.py` e autorização admin em 3 camadas — **sem achado**, padrão sólido | — | `auth.py`, `app.py`, `data/admin_usuarios.py` |

---

## 1. `auth.py` — login/sessão

`auth.py` tem **34 linhas de lógica real** (o resto é CSS/HTML da tela de apresentação). Não existe
gestão própria de senha, token, cookie ou sessão no projeto: tudo delega para `st.login()`/
`st.user` nativos do Streamlit (OIDC do Google). `logado()` é `bool(st.user.is_logged_in)`;
`dados_usuario()` lê `st.user.sub` (ID estável do Google, nunca o e-mail) e `st.user.email` já
normalizado para minúsculo.

**Avaliação:** superfície de ataque mínima por desenho — o projeto não reimplementa OAuth, não
guarda senha, não gera token próprio. `sub` (não o e-mail) é a chave de identidade usada em toda
tabela de dado de usuário (`user_prefs.sub`, `posicoes_carteira.sub`), o que é a escolha correta
(e-mail pode ser reciclado/alterado; `sub` do Google não). Nenhum achado de segurança aqui.

### Autorização de admin — 3 camadas independentes, confirmadas por leitura

1. **Navegação** (`ui/workspace.py:disponiveis`): subabas com `admin=True` (SISTEMA, SAÚDE DOS
   DADOS, USUÁRIOS) só entram na lista se `eh_admin=True`.
2. **Dispatch** (`app.py:1148-1175`): reconfirma `_eh_admin` antes de chamar `render_sistema`/
   `render_saude_dados`/`render_usuarios` — mesmo que a rota chegasse por URL direta ou estado de
   sessão reaproveitado, quem não é admin recebe só `st.error("Acesso restrito a
   administradores.")`.
3. **Dado** (`data/admin_usuarios.py:_admin_autorizado`): reconfirma de novo **antes de qualquer
   query ao Supabase** — um e-mail fora da lista nunca recebe linha real, nem por bug nas camadas
   1/2.

Lista de admin (`config.obter_emails_admin()`): lê `st.secrets["admin"]["emails"]`; sem esse
secret configurado, cai num fallback de 1 e-mail fixo no código
(`_EMAILS_ADMIN_PADRAO = ["rodrigo.costa.souza2005@gmail.com"]`) — documentado explicitamente como
provisório ("repo público: não deixar e-mail pessoal fixo no código"). Não é um achado novo (já
documentado no próprio `config.py`), mas vale registrar que a ação pendente (configurar o secret)
continua pendente.

**Achado #3 (BAIXO):** a comparação em `app.py:329` (`usuario["email"] in
config.obter_emails_admin()`) e em `ui/usuarios_tab.py:220` são *case-sensitive* no lado da lista
retornada por `obter_emails_admin()` — `usuario["email"]` já vem sempre minúsculo (`auth.py:20`),
mas se o secret `admin.emails` for digitado com qualquer letra maiúscula, essas 2 checagens
deixam de reconhecer o admin. Já a camada de dado (`data/admin_usuarios.py:_admin_autorizado`)
normaliza os dois lados (`.lower()` em ambos). Resultado possível: um admin com secret mal
digitado passaria pela camada 3 mas seria bloqueado pelas camadas 1/2 — **nunca o contrário**
(não é uma forma de acesso indevido, só um "cadê meu acesso" confuso se o secret tiver case
diferente do fallback). Risco real baixo; mencionado porque está na mesma função (`config.py`) que
toda a autorização admin do projeto depende.

---

## 2. `ui/usuarios_tab.py` / `data/admin_usuarios.py` — painel USUÁRIOS

**Confirmado por leitura + pelos 180 testes passando:** este painel é **somente leitura**. Não
existe nenhuma função de escrita/edição/exclusão de usuário em todo o módulo — nem em
`data/admin_usuarios.py` nem em `ui/usuarios_tab.py`. O pedido da missão menciona "CRUD de
usuário, permissões" como algo a confirmar; a resposta real é que **não há CRUD aqui**, só:

- `obter_usuarios_admin`: lista `user_prefs` paginada (`range`, blocos de 500), normaliza
  `status_inscricao` (inscrito/recusou/não respondeu) a partir de `preferencias` — nenhuma coluna
  nova, reaproveita a mesma tabela do Morning Call.
- `diagnosticar_usuarios_admin`: diagnóstico read-only (`select ... limit(1)`) para expor a causa
  real de falha (achado histórico de 2026-10-19: mensagem genérica "Supabase indisponível" escondia
  erro real de coluna ausente por migração não aplicada).
- `ui/usuarios_tab.py`: métricas (`calcular_metricas`, função pura testável sem Streamlit/Supabase),
  filtro por busca/inscrição/atividade, export CSV.

Toda consulta filtra por `_admin_autorizado(email_admin)` **antes** de tocar o Supabase — um
e-mail fora da lista recebe `None`, nunca um dado real, mesmo chamando a função direto (não só
pela UI).

**Export CSV — mitigação correta confirmada:** `_celula_segura_csv` prefixa com `'` qualquer
célula que comece com `=`, `+`, `-`, `@` (ou `\t`/`\r` líder) — mitigação padrão OWASP contra
injeção de fórmula em planilha (CSV aberto no Excel/Sheets executando conteúdo como fórmula). É
necessária porque `email` pode vir de texto digitado manualmente pelo próprio usuário (banner de
onboarding, quando a conta Google não tem e-mail válido) — `.lstrip()` antes de checar o prefixo,
porque `email_valido()` não remove espaço líder do valor efetivamente salvo. Implementação correta
e testada (`tests/test_usuarios_tab.py`).

**Validação real:** `tests/test_admin_usuarios.py` e `tests/test_usuarios_tab.py` cobrem
`_admin_autorizado` rejeitando e-mail fora da lista, paginação (>500 linhas), distinção None/[] em
toda função, métricas com dados reais e casos de borda (datas ausentes). Todos passam (ver seção
5). Como o painel é 100% leitura, não houve necessidade — nem risco — de criar e remover um
registro de teste; não há nenhuma operação de escrita para validar.

---

## 3. `data/carteira_recomendada.py` / `jobs/carteira_recomendada_job.py` — Carteira Recomendada

### 3.1 Fonte da recomendação

Confirmado por leitura (`data/carteira_recomendada.py:1-180`, `_extrair_sinal`,
`montar_carteira_recomendada`): a carteira é montada **100% a partir do Comitê de Investimentos**
(`coordenador_analises`, via `data/coordenador_central/*` e `data/research/sinal.py`) — nunca um
score ou preço-alvo próprio. Critério de seleção: `sinal == "COMPRA"` e **as duas confianças** do
consolidado (`sinal_comite.confianca` e `confianca.categoria`, a mais exigente das duas) diferentes
de `INSUFICIENTE` — esse cruzamento das duas confianças é o fix da PR #372 (antes só a menos
rigorosa das duas era checada), já mergeado, não reaberto aqui. Peso igual entre selecionados,
nunca acima de `peso_maximo_pct` (15% padrão); limite de 3 ativos por setor; cenários
(conservador/base/otimista) derivados só de números já calculados pelo Comitê, nunca um valor
novo.

### 3.2 O job roda de verdade?

**Sim, confirmado pela cadeia completa:**
- `jobs/comite_noturno.py:276-281` importa e chama `jobs.carteira_recomendada_job.executar()`
  dentro de `try/except` próprio (isolado — falha na carteira nunca derruba o status do Comitê).
- `.github/workflows/comite-noturno.yml` dispara `jobs/comite_noturno.py` 1x por noite (seg-sex,
  ~19h45 BRT) + 4 disparos de reserva até 20h49 BRT (mesma mitigação de "GitHub Actions
  atrasa/descarta schedule sob carga" já documentada em outras partes do projeto/MANUAL.md).
- `executar()` nunca lança (`try/except` cobrindo tudo), sempre retorna `True`/`False` com log —
  confirmado pelos testes `test_executar_nunca_lanca_mesmo_com_falha_inesperada` e os 2 testes de
  degrade seguro (carteira vazia / `salvar_carteira` falhando).

### 3.3 Achado real — tickers que saem da carteira nunca são removidos de `carteira_recomendada_itens`

`salvar_carteira(itens, agora)` faz **upsert por ticker** só dos itens da rodada **nova**
(`itens_novos`, a lista retornada por `montar_carteira_recomendada()` nesta execução) — nunca um
`DELETE` dos tickers que **saíram** da seleção. Confirmado por 3 fontes:

1. Leitura de `salvar_carteira` (`data/carteira_recomendada.py:566-597`): o loop só itera sobre o
   `itens` recebido como argumento; não existe nenhum `.delete()` em todo o módulo.
2. `jobs/carteira_recomendada_job.py:258`: `salvar_carteira(itens_novos, agora=agora)` — só os
   itens da rodada atual, nunca o `anterior` lido antes.
3. **Teste já existente confirma esse comportamento exato**
   (`tests/test_carteira_recomendada_job.py:219-240`,
   `test_executar_fluxo_completo_registra_so_o_que_mudou_e_grava_acompanhamento`): com `anterior`
   contendo PETR4+ITUB4 e `novo` contendo PETR4+WEGE3 (ITUB4 saiu, WEGE3 entrou), o teste afirma
   `salvar.assert_called_once_with(novo, agora=_AGORA)` — ou seja, `salvar_carteira` é chamado só
   com `[PETR4, WEGE3]`. ITUB4 nunca é passado para `salvar_carteira`, então sua linha em
   `carteira_recomendada_itens` **permanece intacta e desatualizada para sempre** (só ganha um
   evento `saida_da_carteira` em `carteira_recomendada_historico`, que é uma tabela diferente).

**Por que isso importa:** `obter_ultima_carteira_persistida()` é documentada como "o snapshot
VIGENTE" e é a fonte de `item_atual` em `estado_tese()` (`em_carteira = item_atual is not None`).
Como a linha de um ticker que saiu nunca é removida, `item_atual` para esse ticker **nunca vira
`None`** por este caminho — o que significa que `_classificar_estado()` nunca cairia no ramo que
trata corretamente "ativo saiu da carteira" (linhas 896-919 de `data/carteira_recomendada.py`,
que dependem exatamente de `item_atual is None`), se algum dia for chamado para um ticker fora da
lista viva.

**Por que isso não quebra nada visível HOJE:** confirmei (via `grep` de todos os callers) que
`estado_tese()` só é chamado por `ui/carteira_recomendada_tab.py:524`, dentro de um loop que itera
só sobre `item["ticker"] for item in itens` — `itens` é o retorno **vivo** de
`montar_carteira_recomendada()` na mesma renderização, nunca um ticker escolhido livremente. Como
o ticker sempre está na lista viva quando a função é chamada, `item_atual` normalmente bate
(assumindo que o job já rodou e persistiu a rodada atual). Ou seja: **o bug é real no dado
persistido, mas não há hoje nenhum caminho de UI que o exponha ao usuário.**

**Risco latente concreto, caso isso mude:**
- `comparar_carteira_persistida_com_atual()` (`data/carteira_recomendada.py:703-765`) lê
  `obter_ultima_carteira_persistida()` inteira e computa `retorno_pct` para **cada linha**,
  inclusive tickers que já saíram há muito tempo. Essa função **não é chamada por nenhum job nem
  UI hoje** (confirmado por `grep` — só testada isoladamente); a própria docstring já avisa
  "pensado pra rodar periodicamente (job futuro, fora do escopo desta missão)". Se algum dia for
  ligada a um job/painel, vai misturar tickers ativos com tickers já saídos há meses, sem
  distinção.
- Qualquer função futura que chame `estado_tese(ticker)` para um ticker fora da lista viva (ex.:
  um link "ver histórico desta tese" a partir de ANÁLISES/Visão 360, pesquisável por qualquer
  ticker) reportaria `em_carteira=True` e classificação `PRESERVADA`/`FORTALECIDA`/`ENFRAQUECIDA`
  mesmo para um ativo que o Comitê já rebaixou e removeu há tempo — o oposto do que o módulo
  pretende garantir ("nunca decide o estado a partir de preço isolado, só do que o Comitê já
  reavaliou").
- A tabela cresce sem limite (nunca é podada), acumulando permanentemente todo ticker que já
  passou pela carteira recomendada desde 2026-11-14.

**Severidade: MÉDIA-ALTA.** Não é uma exposição de dado incorreto ao usuário hoje, mas é uma
inconsistência estrutural real entre o que a documentação do módulo promete ("snapshot vigente")
e o que o código de fato persiste (união cumulativa histórica) — exatamente o tipo de achado que a
missão pediu para verificar ("há inconsistência entre o que o job calcula e o que a UI mostra?").
Não implementado aqui (zero código novo, por instrução da missão); fix natural seria
`salvar_carteira` receber também a lista de tickers que saíram (já disponível em
`calcular_revisoes`) e fazer `.delete().in_("ticker", tickers_saida)` — delete **filtrado e
explícito por lista de tickers específicos**, nunca um `delete()` sem filtro (coerente com a regra
do projeto "nunca deletar em massa tabela compartilhada").

### 3.4 Outras observações (sem achado de bug)

- A classificação de estado (`_classificar_estado`) já documenta sozinha, na própria docstring
  (linhas 867-885), que os ramos de mudança de `sinal_comite`/`confianca_comite` são hoje "código
  morto em produção" porque `carteira_recomendada_itens` nunca teve essas colunas (migration
  proposta, não aplicada, decisão pendente do Rodrigo) — achado já conhecido e documentado pelo
  próprio projeto, não reaberto aqui.
- O comentário de `montar_carteira_recomendada` sobre "o excedente de quem bateria no teto é
  redistribuído pelos demais" é um pouco impreciso: como o peso é **igual para todos** os
  selecionados (`peso_igual = min(peso_maximo_pct, 100/n)`), não existe redistribuição
  individualizada — ou todos ficam com a fração igual (soma 100%) ou todos ficam no teto (soma
  < 100%). Comportamento correto, só a frase da docstring é um pouco enganosa; não é um bug de
  cálculo.

---

## 4. `data/posicoes.py` — posições reais do usuário

### 4.1 Como é rastreado

Uma linha por `(sub, ticker)` em `posicoes_carteira` (chave primária composta) — `sub` sempre vem
de `usuario["sub"]` (confirmado em todos os 3 call sites: `ui/radar_tab.py:413,447,562`), nunca de
entrada de texto do usuário. `salvar_posicao` é upsert (`on_conflict="sub,ticker"`); cadastrar de
novo o mesmo ticker **substitui** `quantidade`/`preco_medio` inteiros, nunca soma/faz média
automaticamente com a posição anterior — documentado explicitamente no código.

### 4.2 Cálculo de P&L

`data/radar.py:_posicoes_com_cotacao` (linha 505): `lucro_pct = (preco_atual - preco_medio) /
preco_medio * 100`. Matematicamente correto para uma posição com preço médio já consolidado — é
exatamente a fórmula de retorno percentual simples sobre o preço médio informado. `valor_atual =
quantidade * preco_atual` e `valor_investido = quantidade * preco_medio` também corretos. Nenhum
erro de cálculo encontrado em `risco_carteira` (concentração, correlação, volatilidade, drawdown,
cenário de beta) — todos os números usados vêm de histórico/cotação real, nunca inventados; ticker
sem cotação ou sem histórico suficiente é listado como ausente (`tickers_sem_preco`/
`tickers_sem_historico`), nunca silenciosamente ignorado ou zerado.

**Achado #4 (BAIXO, UX, não é bug de cálculo):** como `salvar_posicao` substitui em vez de somar,
se o usuário comprar mais do mesmo ticker num segundo momento e simplesmente informar a nova
compra isolada (sem recalcular manualmente a média ponderada entre a posição antiga e a nova), ele
**perde silenciosamente** a quantidade/preço anterior — a tela não avisa isso no momento do
cadastro (`ui/radar_tab.py:_formulario_posicao`, linhas 383-418), só o docstring do código avisa.
Risco real de dado de posição ficar incorreto por mal-entendido do usuário sobre o comportamento
do campo, não um erro do sistema em si.

### 4.3 `posicao_valida` (já corrigido, não reaberto)

A PR #254 já corrigiu `posicao_valida` para usar `math.isfinite()` (antes aceitava `inf` como
positivo válido). Confirmado presente no código atual e coberto por teste de regressão
(`tests/test_posicoes.py`) — não há nada a corrigir aqui.

---

## 5. Validação executada

```
python -m pytest -q tests/test_admin_usuarios.py tests/test_carteira_recomendada.py \
  tests/test_carteira_recomendada_job.py tests/test_carteira_recomendada_leitura_20261118.py \
  tests/test_carteira_recomendada_tab_ui.py tests/test_posicoes.py \
  tests/test_sistema_tab_agendamentos.py tests/test_usuarios_tab.py \
  tests/test_user_prefs_onboarding.py tests/test_user_prefs_assinantes.py
```
→ **180 passed**, zero falha, zero skip.

Além disso, confirmei que todos os 9 módulos do escopo importam sem erro
(`python -c "import ui.usuarios_tab, ui.carteira_recomendada_tab, ui.sistema_tab,
data.admin_usuarios, data.carteira_recomendada, data.posicoes, data.user_prefs, auth, config"`).

**Não validado (declarado explicitamente, regra 6 do CLAUDE.md):**
- Nenhuma chamada real ao Supabase de produção — este worktree não tem `.streamlit/secrets.toml`
  configurado, então nem seria tecnicamente possível a partir daqui. A missão também pediu
  cuidado extra nesta área ("trate com cuidado extra... nunca escreva/altere nada").
- Não foi criado/removido nenhum registro de teste em nenhum banco (a instrução da missão permitia
  isso só se necessário para validar escrita; como USUÁRIOS é 100% leitura e as funções de escrita
  de `posicoes.py`/`carteira_recomendada.py` já têm cobertura de teste com cliente fake
  equivalente a Supabase real — `_TabelaMemoria`/`_ClienteMemoria` em
  `tests/test_carteira_recomendada.py` — não havia necessidade real de tocar produção nem um
  banco de teste externo).
- Não foi confirmado ao vivo se o cron do GitHub Actions de fato disparou nas últimas execuções
  reais (histórico de execuções do Actions não foi consultado nesta missão) — só a existência e a
  ligação correta do workflow/job foram confirmadas por leitura de código.

---

## 6. O que precisa de decisão do Rodrigo

1. **Achado #1 (carteira):** autorizar uma PR separada que faça `salvar_carteira` também remover
   (`.delete().in_("ticker", [...])`, filtrado pela lista explícita de tickers que saíram nesta
   rodada — nunca um delete sem filtro) os tickers que saíram da seleção, mantendo
   `carteira_recomendada_itens` como um snapshot vigente de verdade. Zero código feito nesta
   missão (auditoria pura).
2. **Achado #3 (case do e-mail admin):** se quiser, normalizar `.lower()` nas 2 checagens que
   faltam (`app.py:329`, `ui/usuarios_tab.py:220`) para o mesmo padrão já usado em
   `data/admin_usuarios.py` — risco de regressão mínimo, mudança de 2 linhas.
3. **Achado #4 (UX de posição):** se vale adicionar um aviso explícito na UI de cadastro de
   posição avisando que uma 2ª compra do mesmo ticker substitui (não soma) a posição anterior, ou
   mesmo oferecer o cálculo de média ponderada automaticamente na própria tela (mudança de
   produto, não só de aviso).
4. **Pendência já conhecida, não desta auditoria:** migration que adicionaria
   `sinal_comite`/`confianca_comite`/`score_comite` a `carteira_recomendada_itens` continua sem
   aplicação (proposta em `sql/carteira_recomendada.sql`, decisão pendente do Rodrigo desde
   2026-11-23) — sem ela, parte do "estado da tese" (mudança contínua de sinal/confiança) continua
   com os ramos de código já documentados como inativos.

Nenhum destes 4 pontos foi implementado nesta missão — auditoria pura, PR só com este documento.

---

## Referências

- PR #254 (`carteiras-backoffice-auditoria-20261105`) — auditoria anterior desta mesma área, achou
  e corrigiu `posicao_valida` (inf/nan); escopo estreito, não repetido aqui.
- PRs #367/#368 (auditoria completa 2026-11-26) — confirmaram que duplicação de e-mail em
  `user_prefs` é esperada por desenho (PK em `sub`), não reaberto aqui.
- PR #372 (integridade analítica, 2026-11-29) — fix das duas confianças checadas em
  `montar_carteira_recomendada` (`confianca_evidencia`), já vigente, não reaberto aqui.
- `sql/posicoes.sql`, `sql/schema.sql` — confirmação de que RLS está ativado SEM policies em
  ambas as tabelas (`posicoes_carteira`, `user_prefs`), por desenho documentado do próprio
  projeto (backend usa `service_role`/`secret` key, que sempre ignora RLS).

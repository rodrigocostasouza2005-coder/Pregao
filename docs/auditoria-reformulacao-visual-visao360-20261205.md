# Auditoria — reformulação visual institucional da Visão 360 (Seção 7 do pedido)

**Missão:** só auditoria + plano, **zero código novo**. Escopo: `ui/visao_360_tab.py` (2501
linhas), `ui/design_system.py`, `style.css` (seção "DESIGN SYSTEM COMPARTILHADO"), e os pontos de
`ui/coordenador_tab.py` que a Visão 360 reaproveita diretamente.

**Gatilho:** Seção 7 do pedido original do Rodrigo ("transformar Research & Valuation numa
plataforma institucional") — reclamação de legibilidade/hierarquia/organização na tela de análise
de 1 ativo, que já recebeu 3 fases novas na mesma missão (Fase 1-B Perfil, Fase 2 cobertura de
research, Fase 3 indicadores, Fase 5 Excel) e pode estar sobrecarregada. **Nunca auditado com
código real antes** — era só texto do pedido.

**Como foi feito:** leitura linha a linha do arquivo inteiro (`ui/visao_360_tab.py`,
`ui/design_system.py`, as seções relevantes de `style.css`), grep dirigido por padrões concretos
(`font-size` pequeno, `st.expander`/`st.tabs`/`segmented_control`, `title=`/`help=`), e execução real
de `streamlit.testing.v1.AppTest` (rede real, sem mock) para **PETR4** e **BBSE3** a partir deste
worktree isolado — as duas execuções terminaram sem excessão (`at.exception` vazio), com 23,2 s e
9,8 s de execução real (confirma chamada de rede real a yfinance/Supabase, não cache frio
instantâneo).

**Limitação declarada (honesta, não contornável neste ambiente):** não há browser real disponível
aqui. AppTest prova "a tela renderiza sem exceção, com o HTML/CSS que o código de fato gera" — não
prova como isso fica visualmente na tela (zoom real, quebra de grid em 1024px/1920px/2560px,
contraste percebido). A validação visual de verdade só acontece depois, em `streamlit run` local +
Playwright real, igual a toda mudança de UI/UX desta linha de trabalho (ver seção 5).

---

## 1. O que já existe e não deve ser reinventado

A suspeita inicial da missão ("a tela pode estar sobrecarregada, inconsistente entre seções") só se
confirmou **parcialmente**. Achados positivos, confirmados lendo o código:

- **`ui/design_system.py` já é um design system real e já é usado de forma consistente** em quase
  todas as 6 seções da tela (Veredito, Visão executiva, Fundamentos, Valuation, Research,
  Evidências) — `ds.secao()` para cabeçalho de bloco, `ds.faixa_metricas_html()` para números,
  `ds.badge_html()` para selos, `ds.tabela_html()` para tabela densa, `ds.vazio()` para estado vazio.
  A inconsistência de estilo entre seções que a missão suspeitava **não é o problema dominante** —
  é pontual (ver achado 4 abaixo), não sistêmica.
- **Expandir/recolher já existe** (`st.expander`), em 4 pontos: `_render_score_detalhado` (linha
  706, "Como o score foi calculado"), `_render_research` (linhas 2178 e 2212, publicações/links e
  cobertura indisponível), `_render_evidencias` (linha 2329, "Conclusão consolidada completa"). Já
  segue a regra certa: conclusão primeiro, aprofundamento opcional dentro de um expander.
- **Navegação por seções já existe e foi uma decisão deliberada, não uma lacuna**: o "andar"
  APROFUNDAMENTO usa `st.segmented_control` (linha 2486), explicitamente **em vez de** `st.tabs`
  — a docstring do módulo (linhas 28-33) documenta por que: `st.tabs` executa as 5 abas em todo
  rerun (cada uma bate rede/Supabase) e empilha 5 telas de conteúdo numa rolagem só. Propor
  `st.tabs` no plano desta auditoria seria desfazer uma decisão de performance já tomada e testada.
  Mesmo padrão em `_render_pareceres` (linha 2004) para a lista de especialistas.
- **Hierarquia em 3 andares já existe** (DECISÃO sempre visível → ANÁLISE sempre visível →
  APROFUNDAMENTO sob seletor), com 6 painéis `st.container(border=True)` cada um com
  `ds.painel_titulo()`. Isso já cobre boa parte do pedido de "hierarquia clara".

Conclusão da seção: o trabalho real desta auditoria não é "reorganizar do zero" — é **ajustar
escala tipográfica, fechar 2-3 lacunas pontuais e esclarecer 1 ambiguidade de escopo**, dentro da
estrutura que já existe.

---

## 2. Achados reais (com código/linha específica)

### 2.1 [ALTO IMPACTO, BAIXO ESFORÇO] Texto corrido pequeno demais, sistêmico — não é só desta tela

Os tamanhos abaixo vêm de `style.css` (seção "DESIGN SYSTEM COMPARTILHADO", linhas 1658-1824) e são
usados por `ui/design_system.py` em TODAS as abas, não só na Visão 360:

| Classe | `font-size` | Em px (raiz 16px) | Uso |
|---|---|---|---|
| `.ds-rotulo` | 0.6rem | 9,6px | micro-rótulo acima de todo número da tela |
| `.ds-badge` | 0.6rem | 9,6px | todo selo (status, recomendação, confiança) |
| `.ds-metrica-nota` | 0.6rem | 9,6px | nota explicativa sob cada métrica |
| `.ds-secao-nota` | 0.62rem | 9,9px | contagem/fonte ao lado de cada cabeçalho de seção |
| `.ds-tabela th` | 0.62rem | 9,9px | cabeçalho de toda tabela densa |

A Visão 360 **soma CSS próprio igualmente pequeno** por cima (`_CSS_V360`, linhas 129-229):

| Classe | `font-size` | Conteúdo real carregado nela |
|---|---|---|
| `.v360-status` | 0.64rem | "ATRASADA (Yahoo Finance...) · consultado em 18:02..." — texto analítico, não decoração |
| `.v360-nota` | 0.66rem | justificativa do sinal, limitações de confiança, método de valuation usado, sensibilidade do DCF — **a explicação mais importante da tela**, no menor tamanho de fonte dela |
| `.v360-aviso-confianca` | 0.68rem | "Sinal direcional com evidência insuficiente... trate como hipótese a confirmar" — o aviso mais crítico de toda a tela |
| `.st-key-v360_acoes button` | 0.66rem | rótulo dos botões de ação rápida (Notícias/Research/Fundamentos/Valuation/Comitê) |

O problema não é decoração pequena — é que o texto **analiticamente mais denso de significado**
(avisos de confiança, justificativas, método usado) está no mesmo tamanho minúsculo que rótulos
puramente decorativos. Isso bate direto com a reclamação "textos excessivamente pequenos" e
"indicadores importantes sem destaque adequado" do pedido original.

**Implicação de escopo:** como são classes compartilhadas por `ui/design_system.py`/`style.css`,
subir o tamanho aqui afeta TODAS as abas que usam o design system (Watchlist, Research Radar,
Comitê, Carteiras, Morning Call, não só Visão 360) — decisão a confirmar com o Rodrigo antes de
implementar (ver plano, Fase 1).

### 2.2 [MÉDIO IMPACTO, MÉDIO ESFORÇO] Bloco de texto longo sem quebra visual nem limite de largura

`ui/coordenador_tab.py:769` (`render_perfil_identificacao`, reaproveitada por
`_render_visao_executiva` em `ui/visao_360_tab.py:1057`):

```python
st.markdown(
    f"<div style='font-size:0.78rem; line-height:1.5;'>{html.escape(str(pergunta.get('dado') or ''))}</div>",
    unsafe_allow_html=True,
)
```

Medido com AppTest real (PETR4): **1637 caracteres** de descrição de negócio (texto em inglês vindo
do yfinance) num único parágrafo, sem `max-width`, sem destaque de termos, sem quebra em frases —
diferente de `.v360-texto` (linha 177 de `_CSS_V360`), que já limita a `max-width: 78ch`
explicitamente "porque linha longa demais destrói a legibilidade". Esse bloco específico renderiza
dentro de uma coluna de 50% (`st.columns(2)` em `_render_visao_executiva`, linha 1054) — em telas
largas (1920px+), a coluna ainda fica larga o suficiente para produzir linhas de texto corrido bem
acima do que se lê confortavelmente. É exatamente o padrão "blocos com textos longos e difíceis de
escanear" do pedido.

**Nuance de escopo:** essa função é compartilhada com `ANÁLISES > Perfil da Empresa` — qualquer
correção de CSS nela precisa confirmar que não quebra a outra tela (reler
`tests/test_coordenador_tab_perfil_empresa.py` antes de mudar).

### 2.3 [MÉDIO IMPACTO, BAIXO ESFORÇO] Ausência de tooltip em indicador técnico

Busca por `title=`/`help=` no arquivo inteiro (2501 linhas) encontrou:

- **1 único `title=`** (linha 1569), no valor esperado ponderado do DCF.
- **2 `help=`** (linhas 1943 e 1949), ambos nos `number_input` de Ke/g do P/VP Gordon.

Fora esses 3 pontos, **nenhum** dos ~35 indicadores técnicos da grade de Fundamentos (ROIC, ROIC −
Ke, EV/EBIT, P/FCF, CAGR de receita, cobertura de juros, giro de ativos, conversão EBITDA→caixa,
FCO, P/L mediana do setor etc., ver `_render_fundamentos`, linhas 1265-1355) tem explicação atada a
ELE — a explicação mora só na nota de rodapé **da categoria inteira** (`nota_fonte`, 0.66rem,
compartilhada por 6-9 indicadores ao mesmo tempo). Um usuário olhando "ROIC − Ke (p.p.)" sem ler o
parágrafo de rodapé não tem como saber, só olhando pro número, que "Ke" aqui não é o WACC completo.
Isso é a lacuna real atrás de "ausência de tooltip em indicador técnico, tooltips explicativos" do
pedido.

### 2.4 [BAIXO IMPACTO, BAIXO ESFORÇO] Espaço vazio sem função, reproduzível

`_render_cabecalho` (linha 487):

```python
+ f"<div class='v360-cotacao-extra'>{ds.faixa_metricas_html(extras, minimo=168)}</div>"
```

`ds.faixa_metricas_html([])` devolve string vazia quando `extras` está vazio (nenhum de
máx/mín-dia, volume, 52 semanas, valor de mercado disponível) — mas a `<div
class='v360-cotacao-extra'>` continua sendo emitida, vazia, ocupando sua coluna `1fr` dentro do
grid `.v360-cotacao` (linha 149-152 de `_CSS_V360`). É um espaço reservado sem conteúdo — pequeno,
mas é exatamente o tipo de "espaço vazio sem função" citado no pedido, e acontece de fato (ex.:
ativo cuja cotação não trouxe todos os campos nesta consulta).

### 2.5 [AMBÍGUO — decisão de escopo, não é defeito visual] "Demonstrações financeiras" não existe como seção

A hierarquia pedida pelo Rodrigo na Seção 7 lista explicitamente "demonstrações financeiras" como
um andar da tela. Busca em `ui/visao_360_tab.py` e em todo `ui/` por `balanço patrimonial`,
`demonstrações`, `DRE`, `balance_sheet`, `income_stmt`, `cashflow` confirma: **não existe, em
nenhuma tela do app, uma seção que mostre a linha de balanço/DRE/fluxo de caixa crua** — só
indicadores DERIVADOS dessas fontes (`obter_fundamentos_avancados` lê `income_stmt`/
`balance_sheet`/`cashflow` do yfinance internamente, mas só expõe razões calculadas: EV/EBIT, CAGR,
cobertura de juros, giro de ativos — nunca a linha "Receita líquida: R$ X" do próprio balanço).

Isto não é um problema de reorganização visual — é uma pergunta de escopo sem resposta ainda:
1. O Rodrigo quis dizer "os indicadores que vêm das demonstrações financeiras" (o que já existe,
   sob o nome "Indicadores Fundamentalistas")? Nesse caso é só um ajuste de rótulo/expectativa, zero
   código.
2. Ou ele quer de fato uma tabela com as linhas do balanço/DRE/DFC, lado a lado por período? Nesse
   caso é uma FEATURE NOVA (dado que não é lido/exposto hoje), fora do escopo de "reorganizar o que
   já existe" — precisaria de missão própria, com o Rodrigo confirmando antes.

**Não assumi nenhuma das duas leituras** — está registrado aqui para ser perguntado, não decidido
por mim.

---

## 3. O que NÃO foi encontrado (contrariando a suspeita inicial)

- **Inconsistência de estilo entre seções** (card numa seção, nada na outra; cor de destaque numa,
  ausente na outra): não confirmada como problema sistêmico. As 6 seções principais usam os mesmos
  helpers do design system de forma consistente.
- **Blocos de card genérico de SaaS**: não encontrados — a regra 7 da docstring de
  `ui/design_system.py` ("NÃO: cards genéricos, espaço vazio grande, nada que pareça dashboard
  genérico de IA") está sendo seguida; a tela usa `st.container(border=True)` + `ds.painel_titulo()`
  de forma uniforme, nunca cards com sombra/gradiente.
- **Excesso de informação SEM organização alguma**: a tela tem MUITA informação (2501 linhas de UI
  compondo ~15 blocos de dados), mas já está hierarquizada em 3 andares + seletor de aprofundamento
  — o volume de informação por si não é, sozinho, evidência de falta de organização.

---

## 4. Plano faseado de correção

**Nenhuma destas fases foi implementada nesta auditoria.** Ordem por impacto/esforço.

### Fase 1 — Escala tipográfica (alto impacto, baixo esforço)
Subir os tamanhos de fonte do texto analítico (não decorativo) que hoje está em 0.6-0.68rem:
- `.v360-nota`, `.v360-status`, `.v360-aviso-confianca` (CSS próprio da Visão 360,
  `ui/visao_360_tab.py:_CSS_V360`) — sem risco de afetar outras abas, pode avançar primeiro.
- `.ds-rotulo`, `.ds-badge`, `.ds-metrica-nota`, `.ds-secao-nota`, `.ds-tabela th` (compartilhados em
  `style.css`) — **confirmar com o Rodrigo antes**: mudar aqui afeta toda aba que usa o design
  system, não só Visão 360. Validar visualmente nas telas mais densas (Watchlist, Comitê) antes de
  consolidar.
- Manter os valores já "grandes" como estão (`.ds-metrica-valor-g` 1.1rem, `.v360-preco` 2rem,
  `.v360-rec` 1.5rem) — já cumprem o papel de destaque pedido.

### Fase 2 — Tooltips em indicadores técnicos (médio impacto, baixo esforço)
Estender `faixa_metricas_html()` (`ui/design_system.py`) para aceitar um 4º elemento opcional na
tupla de item (`tooltip`), virando `title="..."` no `<div class='ds-metrica'>` — reaproveita o
atributo HTML nativo já usado 1x (linha 1569), não introduz padrão novo. Popular o tooltip nos
indicadores de sigla/fórmula não óbvia da grade de Fundamentos (ROIC, ROIC−Ke, EV/EBIT, P/FCF,
CAGR, cobertura de juros, giro de ativos, conversão EBITDA→caixa) e do Veredito (score, cobertura).

### Fase 3 — Quebra do texto longo de "O que a empresa faz" (médio impacto, médio esforço)
Em `ui/coordenador_tab.py` (função que produz o `<div style='font-size:0.78rem'>` de
"identificação"): aplicar `max-width` equivalente a `.v360-texto` (78ch) ou quebrar por frase com
`ds.lista_compacta`. **Obrigatório**: reler/rodar `tests/test_coordenador_tab_perfil_empresa.py`
antes e depois — a função é reaproveitada por `ANÁLISES > Perfil da Empresa`.

### Fase 4 — Remover espaço vazio reservado sem conteúdo (baixo impacto, baixo esforço)
`_render_cabecalho`: só emitir `<div class='v360-cotacao-extra'>` quando `extras` não estiver vazio
(mesma condição que já guarda `faixa_metricas_html`).

### Fase 5 — Esclarecer "demonstrações financeiras" com o Rodrigo (pré-requisito para fechar a Seção 7)
Perguntar diretamente: indicador derivado (já existe) ou tabela de balanço/DRE/DFC cru (feature
nova, fora desta missão)? Sem essa resposta, a hierarquia da Seção 7 não pode ser declarada
"atendida" de forma honesta.

### Fase 6 — opcional, menor prioridade
Revalidar `faixa_metricas_html`/grade `auto-fit` em monitor ultra-wide (2560px+) com poucos itens —
risco teórico de lacunas grandes entre métricas que só Playwright real confirma; não há evidência
de código de que isso já aconteça (diferente dos achados 2.1-2.4, que são confirmados).

---

## 5. Aviso explícito — validação obrigatória antes de qualquer push

Esta é uma mudança de **UI/UX visual**. Pela regra já registrada nesta sessão
(`feedback_prototipo_local_antes_de_visual.md`): qualquer implementação das fases acima precisa
rodar em `streamlit run` **localhost**, com validação visual real (idealmente Playwright real, não
só AppTest — `feedback_real_browser_validation.md`), e **esperar aprovação explícita do Rodrigo**
antes de qualquer `push`/PR de código indo além deste documento. Nenhuma fase deste plano deve ser
implementada direto em cima desta auditoria sem esse ciclo local → aprovação.

Esta PR contém **apenas este documento** — nenhum código foi alterado, nenhum merge foi feito.

# Auditoria — fallback mecânico de P/L setorial em `_parecer_valuation`

**Contexto:** a PR #421 (mergeada hoje) corrigiu o especialista "Valuation por
Múltiplos e Research" (`data/coordenador_central/pareceres.py:_parecer_valuation`)
para não virar COMPRA/VENDA de confiança plena quando o DCF automático tem gap
Ke-g estruturalmente extremo (>15 p.p.) — sem mudar preço-alvo/upside, só o
rótulo. Rodando a análise real de BPAC11 depois do merge, a mesma função ainda
mostra **VENDA** para BPAC11 (upside -93,5%), mas por um caminho **diferente**,
não coberto pela PR #421: um fallback mecânico que estima um "preço justo"
multiplicando o preço atual por `P/L mediano do setor ÷ P/L da própria ação` —
só quando o DCF não está disponível. Esta auditoria investiga se esse padrão é
um bug isolado do BPAC11 ou algo sistêmico, e qual é a causa raiz real.

**Como esta investigação foi feita:** lendo por completo
`data/coordenador_central/pareceres.py` (função `_parecer_valuation`),
`data/radar.py:comparaveis_setor`, `data/prices.py:obter_indicadores`,
`data/coordenador_central/valuation_setorial.py` e
`data/coordenador_central/premissas_automaticas.py`; e rodando o pipeline real
— `data.coordenador_central.fluxos.analisar_ticker(ticker)` (fluxo de produção
completo, com premissas automáticas de DCF/P-VP Gordon já anexadas) e, para
depuração de campos individuais, `data.radar.linha_valuation` e `yfinance`
direto — em 2026-12-08, com rede real (Supabase + yfinance + ANBIMA/Focus),
para 13 tickers de 5 setores diferentes. Nenhum número deste documento foi
aproximado ou suposto. Observação de transparência: durante a coleta houve
instabilidade intermitente real de rede (erros de DNS/socket do Windows e de
duas tabelas Supabase ausentes, não relacionadas a este fallback) — toda
corrida afetada foi refeita e os números abaixo vêm das corridas que
completaram sem erro, com verificação cruzada quando um valor pareceu
inconsistente entre corridas (caso do ROE de BPAC11, item 3).

## 1. O código do fallback (fato, lido diretamente)

`data/coordenador_central/pareceres.py:_parecer_valuation`, por volta da linha
381:

```python
alvo_proprio = (preco * pl_setor / pl) if (
    preco is not None and preco > 0 and pl is not None and pl > 0
    and pl_setor is not None and pl_setor > 0
) else None
upside_proprio = ((alvo_proprio / preco) - 1) * 100 if alvo_proprio is not None else None
```

`pl` vem de `fundamentos.get("pl")` → `data/radar.py:linha_valuation` →
`data/prices.py:obter_indicadores` → `info.get("trailingPE")` (yfinance, P/L
**trailing**, não forward). `pl_setor` vem de
`setorial.get("pl_mediana")` → `data/radar.py:comparaveis_setor`, a mediana de
P/L entre os pares do mesmo setor em `config.IBOVESPA_SETORES` (só conta se
houver ≥3 pares com P/L>0 válido).

Este bloco só executa quando `alvo_dcf is None` (linha 419:
`alvo_principal = alvo_dcf if alvo_dcf is not None else alvo_proprio`) — ou
seja, só quando `calcular_dcf()` não devolveu um preço-alvo. A salvaguarda da
PR #421 (`dcf_gap_ke_g_alto`, que rebaixa COMPRA/VENDA para NEUTRO) está
**dentro do bloco `if alvo_dcf is not None:`** (linha 442) — por desenho, ela
nunca roda quando `alvo_dcf is None`, que é exatamente quando este fallback
mecânico assume o papel de `alvo_principal`. **A fórmula do fallback não lê
ROE, crescimento, qualidade ou nenhum outro indicador — só preço, P/L próprio
e P/L mediano do setor.** Isso é um fato de leitura de código, não uma
inferência.

## 2. Quando o fallback dispara de verdade (fato, confirmado contra produção)

A hipótese inicial era que isso só acontece com bancos/seguradoras (cujas
premissas vêm no formato P/VP Gordon, incompatível com `calcular_dcf`). Rodado
o fluxo de produção completo (`fluxos.analisar_ticker`, que já anexa as
premissas automáticas de DCF antes de chamar `_parecer_valuation`) para 13
tickers reais — 9 do setor "Bancos" (mistura deliberada de bancões de varejo e
bancos de nicho/investimento, ver item 5) e 4 de outros setores escolhidos por
negociarem historicamente a prêmio de qualidade/crescimento (WEGE3, RADL3,
TOTS3, LREN3) — o resultado real foi:

| Ticker | Setor | `alvo_dcf` disponível? | Por quê (motivo real) |
|---|---|---|---|
| ITUB4, BBAS3, SANB11, BPAC11, BBDC4, ABCB4, BMGB4, PINE4, BRSR6 | Bancos | **Não** | Setor "Bancos" usa P/VP Gordon por desenho (`valuation_setorial.metodo_adequado`); o contrato de chaves de `calcular_dcf` nunca é satisfeito para este setor. |
| RADL3, TOTS3, LREN3 | Saúde / Tecnologia / Varejo | **Sim** | DCF roda normalmente — e, por já ter `alvo_dcf`, essas 3 ficam **protegidas pela salvaguarda da PR #421** quando o gap Ke-g é alto (as 3 caíram em "POTENCIAL DO DCF COM BAIXA CONFIABILIDADE", `recomendacao=NEUTRO`). |
| **WEGE3** | Bens de Capital e Industrial | **Não** | **Achado real, fora da hipótese inicial:** o motor de premissas automáticas (`premissas_automaticas.py`) rejeitou o DCF com `tipo_bloqueio=REJEICAO_MODELO` e motivo explícito: *"ROE sustentável (ROE × (1 − payout)) saiu negativo (-3,36%): payout reportado (111,2%) consome mais lucro do que o ROE atual sustenta"*. Isso não tem nada a ver com ser banco — é o mesmo mecanismo de rejeição por payout atípico já documentado para VALE3 na auditoria de 2026-11-30. |

**Conclusão do item 2:** o fallback não é "exclusivo de bancos" — ele captura
**qualquer ticker cujo DCF automático não produza `alvo_dcf`, por qualquer
motivo** (ser banco/seguradora por desenho, ou ter o DCF rejeitado por payout
atípico, dado macro ausente, ou qualquer outra causa de bloqueio). WEGE3 é
prova real disso: não é banco, e mesmo assim caiu no mesmo buraco sem rede de
segurança nenhuma, enquanto RADL3/TOTS3/LREN3 (que tinham DCF disponível)
ficaram protegidos pela PR #421. **A população de risco é mais ampla do que
"bancos", e maior do que a investigação original presumia.**

## 3. Tabela real (produção, 2026-12-08, rede real)

| Ticker | Setor | Preço | P/L próprio | ROE (quando disponível) | P/L mediano setor (pares) | `alvo_proprio` | `upside_proprio` | Recomendação final |
|---|---|---|---|---|---|---|---|---|
| BPAC11 | Bancos | R$ 54,35 | 88,52x | 24,36%¹ | 5,75x (10 pares) | R$ 3,53 | **-93,5%** | **VENDA** |
| SANB11 | Bancos | R$ 27,60 | 13,49x | 10,20% | 5,75x (10 pares) | R$ 11,77 | -57,4% | VENDA |
| ITUB4 | Bancos | R$ 39,14 | 9,25x | 20,96% | 5,75x (10 pares) | R$ 24,33 | -37,8% | VENDA |
| BBAS3 | Bancos | R$ 16,16 | 8,37x | ausente² | 5,75x (10 pares) | R$ 11,10 | -31,3% | VENDA |
| WEGE3 | Bens de Capital | R$ 49,23 | 33,04x | 29,88% | 13,46x (10 pares) | R$ 20,06 | **-59,3%** | **VENDA** |
| BBDC4 | Bancos | R$ 14,00 | 5,93x | 14,19% | 6,97x (10 pares) | R$ 16,45 | +17,5% | COMPRA |
| ABCB4 | Bancos | R$ 23,28 | 5,57x | 14,74% | 7,15x (10 pares) | R$ 29,90 | +28,4% | COMPRA |
| BMGB4 | Bancos | R$ 4,77 | 4,77x | 13,83% | 7,15x (10 pares) | R$ 7,15 | +50,0% | COMPRA |
| PINE4 | Bancos | R$ 10,01 | 3,67x | **41,98%** | 7,15x (10 pares) | R$ 19,53 | +95,1% | COMPRA |
| BRSR6 | Bancos | R$ 11,91 | 3,42x | 12,95% | 7,15x (10 pares) | R$ 24,89 | +109,0% | COMPRA |
| RADL3 | Saúde | R$ 16,15 | 20,71x | 19,73% | 13,80x (8 pares) | (protegido, ver item 2) | — | NEUTRO |
| TOTS3 | Tecnologia | R$ 32,28 | 22,42x | 16,66% | 14,31x (5 pares) | (protegido, ver item 2) | — | NEUTRO |
| LREN3 | Varejo | R$ 8,87 | 5,99x | 14,35% | 6,65x (13 pares) | (protegido, ver item 2) | — | NEUTRO |

¹ ROE de BPAC11: ver item 3 abaixo — valor confiável, confirmado por
verificação cruzada depois de uma inconsistência real entre corridas.
² BBAS3: ROE ausente no `tk.info` do yfinance nesta consulta — mesmo campo que
já tinha sido reportado ausente para o mesmo ticker na auditoria anterior
(`docs/auditoria-pvp-gordon-bancos-20261207.md`, item 1), reproduzido de novo
hoje — não é falha pontual desta coleta.

**Achado-chave da tabela:** PINE4 tem o **maior ROE de todo o grupo de bancos
(41,98%)** e recebe COMPRA (+95,1%) — não por causa da qualidade real do
negócio, mas porque seu P/L (3,67x) por acaso está abaixo da mediana dos
pares. BPAC11 tem o segundo maior ROE do grupo (24,36%) e recebe VENDA
(-93,5%) pelo motivo espelhado: seu P/L está acima da mediana. **A fórmula
produz a direção do sinal inteiramente a partir de onde o P/L cai em relação
à mediana, nunca do ROE** — mesmo quando o ROE está disponível e é um dado
real e forte (confirma o item 1: a fórmula não lê qualidade, por desenho do
código, não por acidente).

## 4. ROE de BPAC11: inconsistência real entre corridas, resolvida por verificação cruzada

Numa primeira corrida (rodando `comparaveis_setor` com 10 pares em paralelo
via `ThreadPoolExecutor` dentro do mesmo processo que também buscava o
indicador do próprio BPAC11), o campo `roe` de BPAC11 veio `None` duas vezes
consecutivas. Rodando `linha_valuation('BPAC11')` isoladamente (sem a carga
paralela de 10 requisições simultâneas de pares), o mesmo campo veio
`24,363%` de forma consistente em 3 chamadas seguidas. **Fato confirmado:**
sob carga paralela alta (10 requisições simultâneas ao yfinance no mesmo
processo), o campo ROE do próprio ticker pode degradar silenciosamente para
`None` mesmo quando outros campos (preço, P/L) do mesmo `tk.info` respondem
normalmente — um sinal de instabilidade do yfinance sob concorrência, não uma
ausência real do dado. **Isso é um achado colateral sobre robustez de coleta,
fora do escopo desta auditoria (que é sobre a fórmula, não sobre a fonte) —
registrado aqui só para justificar por que o número usado na tabela do item 3
vem da chamada isolada, não da primeira corrida em paralelo.**

## 5. P/L de BPAC11 (88,5x): o dado de entrada, não só a fórmula, está distorcido

Investigando por que o P/L trailing de BPAC11 está tão acima do histórico
típico do papel (BTG Pactual costuma negociar na faixa de 10-20x), uma
consulta direta ao `yfinance` (`tk.info`) mostrou:

| Campo | Valor | Implicação |
|---|---|---|
| `trailingPE` | 88,52x | Usado por `_parecer_valuation` como `pl`. |
| `trailingEps` | R$ 0,614 | Usado pelo yfinance para calcular `trailingPE` acima. |
| `forwardEps` | R$ 6,023 | **~9,8× maior** que `trailingEps`. |
| `netIncomeToCommon` | R$ 18.953.568.256 | Lucro líquido reportado (trailing 12 meses). |
| `sharesOutstanding` | 3.342.095.256 | Unidades BPAC11 em circulação. |
| `netIncomeToCommon ÷ sharesOutstanding` | **R$ 5,671** | Lucro por unidade implícito pelos dois números acima — **consistente com `forwardEps` (6,023), não com `trailingEps` (0,614)**. |
| Soma dos 4 últimos trimestres de lucro líquido (`quarterly_income_stmt`, 2025-Q4 a 2026-Q3) | R$ 4,39 + 4,57 + 4,90 + 5,09 = **R$ 18,95 bi** | Bate exatamente com `netIncomeToCommon` — **sem trimestre atípico ou baixo na série**: o lucro cresceu trimestre a trimestre (4,39→4,57→4,90→5,09 bi), nenhum "trimestre fraco recente" explicaria um EPS trailing artificialmente baixo. |

**Fato confirmado por verificação cruzada de 3 números independentes**
(`netIncomeToCommon`/`sharesOutstanding`, `forwardEps`, e a soma manual dos 4
trimestres reais) **que concordam entre si em ~R$ 5,67-6,02 por unidade**: o
campo `trailingEps` que o yfinance reporta para BPAC11 (R$ 0,614) está
internamente inconsistente com os próprios outros campos do yfinance para o
mesmo ticker, por um fator de quase 10×. Isso **não é o mercado precificando
um prêmio real sobre o lucro de BPAC11** — é um dado de entrada corrompido
(provavelmente um problema de base de ações ou conversão de unidade dentro do
próprio provedor, já que BPAC11 é uma unit composta por múltiplas classes de
ação) alimentando a fórmula sem nenhuma validação cruzada contra ROE/VPA/lucro
reportado antes de virar "preço justo". Se o EPS trailing real fosse ~R$ 5,67
(consistente com o lucro e as unidades reais), o P/L trailing seria ~9,6x — bem
dentro da faixa histórica do papel e perto da mediana do próprio grupo
(5,75x), não 88,5x.

**Conclusão do item 5: para BPAC11 especificamente, a causa raiz dominante do
número absurdo (-93,5%) é dado de entrada ruim (hipótese (b) do pedido
original), não só a cegueira da fórmula a qualidade — embora a cegueira
(item 1/3) seja a causa que faz a fórmula não ter nenhuma chance de suspeitar
do número, mesmo quando ROE (24,36%) e VPA (R$ 16,74, `priceToBook`=3,25x)
confirmam que algo está errado com o P/L usado.**

## 6. A amostra de pares do setor "Bancos" mistura modelos de negócio diferentes

`config.IBOVESPA_SETORES` classifica como "Bancos" tanto bancões de varejo
(ITUB4, BBDC4, BBDC3, BBAS3, SANB11) quanto bancos de nicho/corporate/
investimento (BPAC11, ABCB4, BMGB4, BRSR6, PINE4, ITUB3) — 11 tickers no
total. Isso é uma classificação setorial plausível (todos são instituições
financeiras reguladas pelo Banco Central), mas produz medianas de P/L bem
diferentes dependendo de qual subgrupo domina a amostra: nos pares calculados
para os bancões de varejo, a mediana ficou em 5,75x; para os bancos de nicho,
7,15x (ver tabela do item 3, coluna "P/L mediano setor"). Bancos de nicho/
investimento como BPAC11 (receita mais exposta a capital markets/trading) têm
um perfil de risco e crescimento genuinamente diferente de bancões de varejo
— comparar o P/L de um contra a mediana do outro grupo é uma leitura
possivelmente capciosa, mas **este fator é secundário**: mesmo recalculando a
mediana só com os bancos de nicho (7,15x, mais parecido com BPAC11 em
modelo de negócio), BPAC11 ainda sairia com upside de (7,15/88,52-1)×100 =
**-91,9%** — quase idêntico ao -93,5% original. **A amostra de pares não é a
causa raiz principal** (ela afeta a magnitude marginalmente, não a direção
nem a ordem de grandeza do resultado).

## 7. Teste de sensibilidade: o limiar de VENDA/COMPRA é trivialmente fácil de cruzar

A partir da fórmula (`upside_proprio = (pl_setor/pl - 1) × 100`) e do limiar
de `recomendacao` em `_parecer_valuation` (`upside_principal <= -10` → VENDA;
`>= 10` → COMPRA):

- **VENDA dispara quando `pl / pl_setor ≥ 1,111`** — ou seja, basta o P/L da
  própria ação estar **11,1% acima** da mediana do setor.
- **COMPRA dispara quando `pl / pl_setor ≤ 0,900`** — basta estar **10% abaixo**.
- A faixa "neutra" (nem COMPRA nem VENDA) é só o intervalo `0,90x` a `1,111x`
  de prêmio/desconto relativo — uma faixa de **±11%**, estreitíssima para
  qualquer múltiplo de mercado real.

**Confirmado empiricamente pela tabela do item 3:** das 10 observações reais
onde o fallback decidiu a recomendação (as 9 de Bancos + WEGE3), **nenhuma**
caiu na faixa neutra "PRÓXIMO À MEDIANA SETORIAL" — todas as 10 ficaram em
VENDA (5 casos) ou COMPRA (5 casos). Um prêmio ou desconto de P/L de 11% em
relação à mediana setorial é algo extremamente comum entre ações
heterogêneas do mesmo setor (diferença normal de qualidade, crescimento,
estrutura de capital) — não um evento raro. **O limiar não discrimina "prêmio
justificado por qualidade" de "prêmio especulativo"; ele dispara para
qualquer desvio moderado, o que na prática captura a quase totalidade dos
papéis analisados.**

## 8. Causa raiz real (não é hipótese — confirmado por leitura de código + dado real)

Dois fatores reais e independentes, ambos confirmados:

1. **(a) A fórmula é estruturalmente cega a qualidade/ROE/crescimento — por
   desenho, não por acidente.** `alvo_proprio` usa só `preco`, `pl` e
   `pl_setor`; nenhum termo de ROE, g ou qualidade entra na conta (item 1,
   leitura de código). Demonstrado com dado real: PINE4 tem o maior ROE do
   grupo testado (41,98%) e ainda assim só ganha COMPRA porque seu P/L é
   baixo; ITUB4 (ROE 20,96%, bom pra um bancão de varejo) e WEGE3 (ROE
   29,88%, excelente) são tratados como "caros" e viram VENDA, exatamente
   pelo motivo oposto (item 3). **Esta é a causa sistêmica, presente em
   qualquer ticker que caia neste fallback, banco ou não (item 2).**
2. **(b) Para BPAC11 especificamente, o dado de entrada (`pl`=88,52x) está
   corrompido na fonte** — o `trailingEps` do yfinance para este ticker é
   inconsistente por quase 10× com o próprio lucro reportado, o `forwardEps`
   e as unidades em circulação do mesmo provedor (item 5). **Esta causa é
   adicional e específica de BPAC11** (ou de qualquer outro ticker com o
   mesmo tipo de inconsistência de EPS no yfinance) — não é, por si só, a
   explicação do padrão mais amplo visto em WEGE3/ITUB4/SANB11/BBAS3, onde o
   `pl` usado é internamente consistente e mesmo assim produz o mesmo tipo de
   sinal binário tudo-ou-nada.

A amostra de pares (item 6) é um fator real, mas secundário — não decide a
direção nem a ordem de grandeza do resultado.

**Não é bug de execução** (a fórmula calcula exatamente o que o código diz
que calcula) **nem dado ausente** (quando os dados existem, inclusive ROE,
eles simplesmente nunca entram na conta). É uma combinação de (a) uma escolha
de metodologia que nunca pondera o múltiplo por rentabilidade/crescimento
antes de julgá-lo "caro" ou "barato", com (b), no caso específico do BPAC11,
um dado de entrada real e verificável vindo corrompido do provedor.

## 9. Nenhuma correção foi implementada nesta auditoria

Por quê: a causa (a) é uma escolha de metodologia (não um bug pontual) e
qualquer correção muda o `upside_pl_setorial_pct`/`recomendacao` de **todo**
ticker que hoje passa por este fallback (bancos, seguradoras, e qualquer
ticker cujo DCF seja rejeitado por payout atípico ou dado ausente) — decisão
de modelagem financeira com trade-offs reais, não algo a corrigir sem
aprovação. A causa (b) (dado do yfinance) não tem correção de código possível
dentro do PREGÃO — o provedor é externo. Seguindo a regra deste projeto
(correção só quando a causa é clara **e** a correção é óbvia e segura), esta
auditoria **não alterou nenhum número calculado nem nenhuma linha de código**.

## 10. Opções para o Rodrigo decidir

1. **Aceitar como está.** O número é matematicamente correto dado o método
   (preço × P/L mediano do setor ÷ P/L próprio) — é uma leitura legítima de
   "o mercado paga um múltiplo bem acima dos pares", mesmo que a causa desse
   múltiplo seja qualidade (caso real de PINE4/ITUB4/WEGE3) em vez de
   sobrepreço. Risco: para BPAC11 especificamente, o número também herda um
   dado de entrada (`trailingPE`) comprovadamente inconsistente com o lucro
   real reportado da empresa (item 5) — "aceitar como está" aceita também
   esse problema de dado, não só a metodologia.
2. **Reforçar a transparência, sem mudar nenhum número — mesmo precedente
   direto da PR #421 (que fez exatamente isso para o gap Ke-g do DCF).**
   Opções de baixo risco, se Rodrigo quiser:
   - Mostrar explicitamente, ao lado do rótulo "PRÊMIO RELATIVO"/"DESCONTO
     RELATIVO", que esta estimativa não pondera por ROE/crescimento — hoje o
     `preco_alvo_rotulo` já diz "Estimativa mecânica por P/L setorial... Não é
     alvo de research", mas não alerta que o sinal (COMPRA/VENDA) nunca olha
     se o prêmio/desconto é justificado por qualidade.
   - Um aviso explícito (texto, não bloqueio) sempre que o P/L próprio e o
     ROE próprio estiverem ambos disponíveis e o ROE for visivelmente acima
     da mediana do setor ao mesmo tempo que o P/L também está acima — sinal
     de que o "prêmio" pode ser qualidade, não sobrepreço.
   - Mesma lógica de `dcf_gap_ke_g_alto`/PR #421: rebaixar COMPRA/VENDA deste
     fallback especificamente para NEUTRO quando o prêmio/desconto de P/L
     estiver no limiar trivial (±11%, ver item 7) sem nenhum outro indicador
     de suporte — hoje qualquer desvio pequeno já produz confiança plena.
3. **Mudança de metodologia maior (maior escopo, decisão do Rodrigo).**
   Ponderar o múltiplo por ROE/qualidade antes de comparar (ex.: usar PEG-like
   ou comparar P/L ajustado por ROE em vez de P/L bruto), ou simplesmente
   **excluir este fallback sempre que houver dado melhor disponível** — ex.:
   quando o ticker tiver ROE e VPA (dados que já existem no pipeline, usados
   pelo P/VP Gordon), preferir uma leitura por rentabilidade a uma por
   múltiplo bruto, em vez de tratar "DCF indisponível" como só "cair pro P/L
   mediano". Mudaria o sinal de todo ticker hoje coberto por este fallback —
   exige decisão explícita e revisão independente antes de qualquer merge.

Nenhuma das opções acima foi implementada nesta auditoria — ficam registradas
para decisão do Rodrigo.

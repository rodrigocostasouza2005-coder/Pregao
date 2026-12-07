# Investigação — P/VP Gordon do BPAC11 (e do setor financeiro) após a PR #413

**Contexto:** revisão independente da PR #413 (fallback real de payout para BPAC11, ainda não
mergeada) recalculou manualmente o P/VP Gordon do BPAC11 com os dados reais do pipeline e achou um
resultado chocante: P/VP justo ≈ 0,85x, preço-alvo ≈ R$ 14,15, contra uma cotação real de
R$ 55,3-55,6 (P/VP de mercado ≈ 3,3x) — um "potencial" de cerca de -74%, para um banco com ROE de
24%. A pergunta do Rodrigo: isso é bug ou limitação estrutural conhecida?

**Como esta investigação foi feita:** lendo por completo
`data/coordenador_central/premissas_automaticas.py` e `data/coordenador_central/
valuation_setorial.py`, e rodando o pipeline real (`data.radar.linha_valuation` →
`premissas_automaticas.montar_premissas_pvp_gordon` → `valuation_setorial.
calcular_pvp_justo_gordon`) com rede real, em 2026-12-07, para BPAC11, BBSE3, ITUB4, BBDC4, BBAS3 e
SANB11 (dado contra os pedidos do Rodrigo de comparar bancos de varejo/investimento e a seguradora
já citada em auditoria anterior como "caso de controle"). Nenhum número deste documento foi
aproximado ou suposto — todos vêm da execução real do código no commit `e5ded7a` (branch da
PR #413) contra yfinance/ANBIMA/Focus ao vivo.

## 1. Resultado real do pipeline (2026-12-07, rede real)

| Ticker | Setor | Beta (PREGÃO) | ROE | Ke (CAPM) | g usado | binding | PVP justo | Preço-alvo | Preço real | Potencial |
|---|---|---|---|---|---|---|---|---|---|---|
| BPAC11 | Bancos | 1,782 | 24,36% | 27,56% | 6,90% | **teto macro** (g_roe=18,22%>teto) | 0,845x | R$ 14,15 | R$ 55,56 | **-74,5%** |
| ITUB4 | Bancos | 1,215 | 20,96% | 23,42% | 5,82% | g_roe (abaixo do teto) | 0,860x | R$ 17,89 | R$ 39,97 | -55,3% |
| BBDC4 | Bancos | 1,508 | 14,20% | 25,56% | 6,64% | g_roe (abaixo do teto) | 0,399x | R$ 7,37 | R$ 14,09 | -47,7% |
| SANB11 | Bancos | 0,748 | 10,20% | 20,01% | 5,01% | g_roe (payout calculado via fallback) | 0,346x | R$ 11,86 | R$ 27,42 | -56,8% |
| BBSE3 | Seguros | 0,389 | 69,75% | 17,39% | 2,20% | g_roe (payout 96,8%) | 4,447x | R$ 30,87 | R$ 35,50 | **-13,0%** |
| BBAS3 | Bancos | 1,489 | — | — | — | — | — | — | — | ROE ausente no yfinance nesta consulta (bloqueado por `DADO_AUSENTE`, não calculado) |

Teto macro = (1+IPCA Focus)×(1+1,5% real) − 1 ≈ 6,90% nesta consulta.

## 2. Beta do BPAC11: real, calculado corretamente, não é outlier absurdo

- `tk.info["beta"]` (campo cru do yfinance) para BPAC11 hoje é **0,311** — bem diferente de 1,78.
- O PREGÃO **nunca usa esse campo** (ver `data/prices.py:_calcular_beta`, docstring explícita:
  "o campo 'beta' do yfinance costuma vir mal calculado pra ações da B3 ... por isso recalculado
  aqui"). O beta real usado no pipeline é cov/var de retornos **semanais** do ticker vs. Ibovespa,
  **2 anos** de histórico — recalculado à mão nesta investigação (mesma fórmula, fora do cache do
  Streamlit) e deu **1,7821**, batendo com o número do revisor independente.
- Comparando contra os outros bancos reais do universo (mesma fórmula, mesmo dia): ITUB4 = 1,22,
  BBDC4 = 1,51, BBAS3 = 1,49, SANB11 = 0,75, BBSE3 = 0,39. BPAC11 é o **maior beta do grupo**, mas
  não é um outlier isolado — BBDC4 e BBAS3 já estão perto de 1,5. Um banco de investimento como o
  BTG (receita mais exposta a capital markets/trading, menor free float relativo, maior
  volatilidade) ter beta ~20% acima dos bancos de varejo grandes é economicamente plausível, não
  um sinal de erro de cálculo.
- **Conclusão do item 2: beta não é a causa raiz.** É real, reproduzível, e consistente com a
  metodologia documentada do projeto.

## 3. A fórmula de Gordon não está "quebrando" perto de Ke≈g neste caso

Ke e g do BPAC11 estão em 27,56% e 6,90% — **gap de 20,7 p.p.**, longe de qualquer singularidade
(Ke−g perto de zero). O mesmo vale para todos os outros tickers testados (gaps entre 15 e 21 p.p.).
Sensibilidade real medida (±2 p.p. em Ke e em g, mantendo os outros parâmetros fixos):

| Ticker | Ke+2pp | Ke-2pp | g+2pp | g-2pp |
|---|---|---|---|---|
| BPAC11 | -8,8% | +10,7% | -2,0% | +1,6% |
| BBSE3 | -11,6% | +15,2% | +11,8% | -9,0% |
| ITUB4 | -10,2% | +12,8% | -2,1% | +1,7% |
| BBDC4 | -9,6% | +11,8% | -17,8% | +14,4% |
| SANB11 | -11,8% | +15,4% | -29,1% | +22,2% |

Variações de 9%-29% para um choque de 2 p.p. são razoáveis (o modelo é sensível, como qualquer
Gordon, mas não está em regime de amplificação por proximidade de singularidade — isso exigiria
variações de centenas de % para o mesmo choque). Em BBDC4/SANB11 a maior sensibilidade a `g` vem de
ROE estar só moderadamente acima de g (numerador pequeno), não de Ke estar perto de g.
**Conclusão do item 3: a hipótese "Ke≈g amplificando erro" não é o que está acontecendo aqui** —
nenhum dos 6 tickers reais testados está perto dessa região.

## 4. O teto macro JÁ cobre o caso "g_roe de um ano não é sustentável pra sempre"

`_g_sustentavel` (premissas_automaticas.py) já aplica `g_base = min(g_roe, teto_macro)`
incondicionalmente, para qualquer ticker — não é um gate que falta, já existe e já está em uso.
Para o BPAC11: g_roe (ROE×(1−payout) do ano corrente) é 18,22%, mas o teto macro (6,90%) vence, e
é o teto que entra na fórmula — **não os 18,22%** que o recálculo manual do revisor usou. Mesmo
assim, o resultado prático (P/VP justo 0,845x) ficou **próximo** do que o cálculo manual simplificado
tinha dado com g_roe não travado (0,654x) — ambos pequenos, porque o problema não é o tamanho do g,
é o tamanho do Ke. **Conclusão do item 4: a salvaguarda já existe e já está funcionando como
projetada; travar g não resolveria a distorção**, porque ela não vem do g.

O que falta, isso sim, é **transparência**: ao contrário do DCF (que tem o flag
`g_roe_rejeitado_para_teto_macro` só para o caso de g_roe negativo redirecionado por setor), o P/VP
Gordon não expõe de forma explícita quando o teto macro venceu o ROE sustentável do ano (como
aconteceu com o BPAC11). Isso é cosmético/transparência, não correção de número.

## 5. BBSE3 não é um "caso de controle que funciona bem" — só é menos dramático

A auditoria de 2026-11-30 (`docs/auditoria-valuation-autonomo-cenarios-20261130.md`, seção 3.2)
já registrava BBSE3 com potencial **negativo em todos os 3 cenários** do P/VP Gordon (-11,1% a
-20,1%) — o mesmo padrão agora visto com o BPAC11, só que de magnitude menor. Hoje (2026-12-07) o
pipeline real confirma: BBSE3 também sai negativo (-13,0%). BBSE3 "parece funcionar bem" só porque
seu ROE é excepcional (69,75%, versus ~1/3 disso nos bancos) — isso compensa boa parte do Ke alto.
Não é que o modelo trate bem o caso Ke-alto/g-baixo para BBSE3; é que BBSE3 tem um ROE grande o
bastante pra o resultado não parecer absurdo. **Conclusão do item 5: BBSE3 tem o MESMO padrão
estrutural, só que mascarado por um ROE muito acima da média.**

## 6. Causa raiz real

Não é bug de código, não é beta errado, não é ausência de teto em g, e não é proximidade de
Ke≈g. A causa raiz é estrutural: **Ke (CAPM) é ancorado na Rf de hoje — o vértice de 5 anos da
curva prefixada ANBIMA, 14,55% nesta consulta — que está historicamente alta** (juro real
brasileiro elevado). Somado a qualquer beta de banco (1,2-1,8 no grupo testado) e ao ERP de
Damodaran (7,3%), Ke sai sistematicamente entre 20% e 28% para QUALQUER banco do universo. Do outro
lado, g é travado por um teto macro (~6,9%) pensado para representar crescimento perpétuo de longo
prazo (IPCA esperado + crescimento real conservador) — uma ideia de "estado estacionário" bem mais
modesta que a Rf corrente. O resultado é um gap Ke−g estruturalmente largo (15-21 p.p. no grupo
testado) para QUALQUER instituição financeira avaliada hoje, que só não produz um "potencial"
visualmente absurdo quando o ROE da empresa é excepcional o bastante para compensar (caso BBSE3).

Isso é uma tensão conhecida em finanças corporativas: usar a taxa livre de risco **à vista** (que
reflete o ciclo de juros atual, inclusive um aperto monetário temporário) como taxa de desconto de
um modelo de **perpetuidade** pressupõe que o patamar de juro real de hoje vale para sempre — uma
premissa tão forte quanto (e menos discutida que) a de usar o g_roe de um único ano como
crescimento perpétuo (que o PREGÃO já trava via teto macro). O PREGÃO já documenta a limitação
"Ke puro, não WACC completo" (falta Kd real) na docstring de `premissas_automaticas.py`; a tensão
Rf-à-vista-vs-perpetuidade não estava documentada até agora.

**Esta distorção é sistêmica ao método P/VP Gordon sob o regime de juros atual do Brasil — afeta
todo o setor financeiro avaliado pelo PREGÃO, não é um problema específico do BPAC11 nem foi
introduzido pela PR #413.** A PR #413 apenas **revelou** o padrão para o BPAC11 (que antes ficava
bloqueado por falta de payout); o padrão já existia e já estava nos dados desde pelo menos a
auditoria de 2026-11-30 contra BBSE3.

## 7. Nenhuma correção foi implementada nesta investigação

Por quê: não há uma correção pontual e segura que resolva a causa raiz real (Ke estrutural alto)
sem ser, ela mesma, uma mudança de metodologia que precisa de decisão do Rodrigo — normalizar/
suavizar a Rf usada no CAPM muda o Ke de **todo** DCF e todo P/VP Gordon do projeto (não só de
bancos), é uma escolha de modelagem financeira com trade-offs reais, não um bug a corrigir.
Travar `g` diferente não ajudaria (já vimos que o teto já vence e mesmo assim o resultado é
pequeno). Seguindo a regra deste projeto (correção só quando a causa é clara **e** a correção é
óbvia e segura), esta investigação **não alterou nenhum número calculado**.

## 8. Opções para o Rodrigo decidir

1. **Aceitar como está.** O número é matematicamente correto dado o método e as premissas
   (Ke puro via CAPM com Rf à vista, g travado por teto macro) — é uma leitura legítima de "o
   mercado está pagando um múltiplo de ROE muito acima do que o CAPM/Gordon justificaria sob o
   juro real atual", não um erro de conta. Risco: a tela pode parecer "quebrada" pra quem não lê a
   observação já existente.
2. **Reforçar a transparência, sem mudar nenhum número.** Duas adições pontuais e de baixo risco,
   se Rodrigo quiser:
   - Expor explicitamente quando o teto macro (não o ROE×(1−payout) do ano) é quem está definindo
     `g` no P/VP Gordon automático — hoje só o DCF tem esse flag (`g_roe_rejeitado_para_teto`
     existe só pro caso de g_roe negativo; o caso "g_roe positivo mas capado pelo teto" não é
     sinalizado em nenhum dos dois motores).
   - Um aviso explícito (texto, não bloqueio) sempre que Ke estiver muito acima do teto macro de
     crescimento (ex.: Ke − teto > 15 p.p.), explicando que o "potencial" reflete o patamar atual
     de juro real brasileiro, não necessariamente uma visão de que a empresa está "74% cara".
3. **Mudança de metodologia (maior escopo, não recomendada sem uma missão própria).** Normalizar a
   Rf usada no CAPM para os modelos de perpetuidade (ex.: média de vários anos da curva, ou um
   patamar de "juro real neutro" declarado como constante do projeto, no mesmo espírito de
   `config.ERP_BRASIL`) — mudaria Ke (e portanto preço-alvo) de **todo** DCF e P/VP Gordon do
   PREGÃO, exige decisão e fonte explícitas, e teria que passar por revisão independente (regra 4
   do CLAUDE.md) antes de qualquer merge.

Nenhuma das opções acima foi implementada nesta investigação — ficam registradas para decisão do
Rodrigo.

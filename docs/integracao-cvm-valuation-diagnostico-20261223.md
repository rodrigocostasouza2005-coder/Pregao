# Integração CVM ↔ Valuation — diagnóstico, reconciliação e proposta de arquitetura

**Data:** 2026-12-23
**Status:** diagnóstico + proposta, nenhuma implementação feita nesta frente
**Escopo autorizado:** investigar, desenhar arquitetura, documentar — nenhuma mudança em produção, nenhum protótipo sem autorização específica, nenhuma unificação dos motores de DCF antes desta proposta ser avaliada

## Contexto

A auditoria institucional de 2026-12-22 encontrou que o motor de valuation (`data/coordenador_central/dcf.py`, `dcf_operacional.py`, `premissas_automaticas.py`, `fluxos.py`) usa **yfinance** como fonte primária de fundamentos históricos (receita, EBITDA, dívida líquida), abaixo de toda a hierarquia de fonte definida pelo Rodrigo (RI > demonstrações oficiais > CVM > B3 > comunicados). Em paralelo, já existe um pipeline CVM real e funcional que não alimenta o valuation — só o Earnings Reviewer. Este documento resolve a próxima pergunta: como integrar.

---

## 1. Diagnóstico do pipeline CVM existente

### 1.1 O que existe

Dois pipelines CVM distintos, não confundir:

- `data/cvm.py` — documentos oficiais (fato relevante, comunicados, proventos) via datasets FCA/IPE. Nenhum número contábil.
- `data/earnings/cvm_dre.py` + `cvm_balanco.py` + `cvm_dfc.py` — números reais de DRE/Balanço/DFC via dataset **ITR** (trimestral), com `cvm_itr_zip.py` cacheando o zip bruto compartilhado entre os três (cache 6h, cooldown de falha de 10min). Fonte: `dados.cvm.gov.br/dados/CIA_ABERTA/DOC/ITR/DADOS/itr_cia_aberta_{ano}.zip`.

A engenharia de baixo nível é sólida e deve ser reaproveitada, não recriada:

- **Reapresentações**: tratadas corretamente (`df[df["VERSAO"] == df["VERSAO"].max()]` nos três módulos) — sempre usa a versão retificadora mais recente.
- **Conversão de unidade**: `_ESCALA_MOEDA_MULTIPLICADOR` (MIL/MILHAO) aplicada por trimestre individualmente, protegendo contra empresa que muda a escala declarada entre períodos (já visto na prática).
- **Dados ausentes**: 4 motivos distintos (`MOTIVO_SEM_CNPJ`, `MOTIVO_FONTE_INDISPONIVEL`, `MOTIVO_SEM_REGISTRO_TRIMESTRE`, `MOTIVO_TRIMESTRE_NAO_SUPORTADO`) — nunca um "ou" genérico, nunca interpolação.
- **Consolidado vs. individual**: sempre pede explicitamente os arquivos `_con` (consolidado) — nunca busca a versão individual/controladora.
- **Bancos/seguradoras**: bloqueados por design (`SETORES_PLANO_CONTAS_INCOMPATIVEL`), não aproximados — confirmado contra ITUB4 real que a conta "2.03" lá é passivo (COSIF), não patrimônio.

### 1.2 Os dois gaps estruturais reais (não bugs rápidos)

**(a) Ausência de Q4/DFP.** O pipeline só consome ITR, e `cvm_dre.py`/`cvm_balanco.py` aceitam só trimestres 1-3 — Q4 isolado nunca é calculado, porque exigiria subtrair o acumulado de 9 meses do anual (derivação que o módulo evita deliberadamente). **Consequência: hoje não existe nenhuma série anual completa derivável deste pipeline.** Isto é pré-requisito para qualquer plano de alimentar o DCF (que pensa em anos) com histórico CVM real — não é um detalhe a resolver depois.

**(b) Cobertura parcial.** `config.IBOVESPA_SETORES` mapeia 150 tickers hoje. Dentro desses: bancos/seguradoras bloqueados por design (item acima, não é falha); pelo menos **JBSS32** (virou JBS N.V., sediada na Holanda) e **MBRF3** (ticker pós-fusão Marfrig+BRF) seguem **sem CNPJ mapeável na CVM** — achado documentado no próprio código, não hipótese.

### 1.3 Não confirmado nesta investigação

- Comportamento exato quando uma empresa só publica demonstração individual (sem consolidado) — não testado.
- Cobertura efetiva exata (quantos dos 150 tickers têm dado CVM completo hoje) — exigiria execução ao vivo extensa, fora do escopo desta investigação isolada.

---

## 2. Reconciliação CVM vs. yfinance (amostra real, 3T2026)

Executada com dado ao vivo para 4 tickers (não os 5-6 planejados — ficou faltando seguradora, por limite de tempo desta execução).

| Ticker | Setor | Receita líquida: CVM vs. yfinance | Divergência | Dívida líquida: CVM vs. yfinance |
|---|---|---|---|---|
| WEGE3 | Industrial | R$ 10.860.809.000 vs. R$ 10.860.809.000 | **0,00%** | −R$1,73bi vs. −R$1,79bi (caixa líq. nos dois, ~3,6% de diferença, explicável) |
| LREN3 | Varejo | R$ 3.521.992.000 vs. R$ 3.521.992.000 | **0,00%** | **−R$463,3mi (caixa líq.) vs. +R$1,36bi (dívida líq.) — sinal invertido** |
| PETR4 | Óleo&gás | R$ 169.353.000.000 vs. R$ 31.063.000.000 | **−81,7%** | não investigado |
| ITUB4 | Banco | CVM recusa (COSIF) vs. R$ 147,1bi (yfinance entrega mesmo assim) | N/A — CVM correto por desenho | `totalDebt` do yfinance = R$1,17tri, mistura depósito de cliente com dívida real |

### Achados que mudam a proposta de arquitetura

1. **Para empresas industriais/varejo com plano de contas padrão, CVM e yfinance batem exatamente** em receita — a reconciliação é barata e de baixo risco nesses casos.
2. **PETR4 é uma exceção grave**: a série trimestral do yfinance parece estruturalmente incompleta/mal populada para esse ticker especificamente (a soma dos últimos 4 trimestres do yfinance ainda fica abaixo de 1 trimestre isolado da CVM, e o `totalRevenue` TTM do próprio yfinance é inconsistente com a série trimestral do mesmo provedor). **Não generalizar "yfinance é confiável pra receita" sem tratar casos assim.**
3. **Bancos/seguradoras**: yfinance não tem o guard que a CVM tem — entrega número onde não deveria (receita de intermediação financeira tratada como receita líquida, dívida que mistura captação de cliente com dívida real). Confirma, com dado ao vivo, o achado F3/F4 da auditoria anterior.
4. **Dívida líquida pode divergir em sinal**, não só em magnitude (caso LREN3) — suspeita mais forte é tratamento diferente de IFRS16/arrendamento entre as fontes, não confirmada linha a linha nesta execução. Isso é estrutural o suficiente para não tratar as duas fontes como intercambiáveis sem reconciliação explícita.

---

## 3. Arquitetura proposta

### 3.1 Princípio

CVM como fonte primária de **histórico realizado**, yfinance como fonte **auxiliar explicitamente identificada** — nunca misturados sem rótulo de origem. Isto não é só mais uma opção de fonte: hoje o valuation não sabe de onde o número que está usando veio; a proposta corrige isso antes de ganhar qualquer sofisticação nova de projeção.

### 3.2 Pré-requisito bloqueante: fechar o gap Q4/DFP

Antes de qualquer DCF usar CVM como primário, o pipeline precisa produzir uma série **anual** completa. Duas opções, nenhuma implementada ainda:

- **(A) Derivar Q4 do acumulado**: ler a conta acumulada de 9 meses (ITR do 3T) e o anual (de onde? exigiria também ler DFP, que é outro dataset CVM — `dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/`), subtrair. Risco: a "derivação deliberadamente evitada" pelo pipeline atual pode ter um motivo real (ex: itens não-recorrentes contabilizados só no anual) que precisa ser investigado antes de confiar na subtração.
- **(B) Consumir DFP diretamente** para o ano fechado, usar ITR só para os trimestres do ano corrente ainda não fechado. Mais simples, mais robusto, mas exige escrever um novo conjunto de leitores (`cvm_dfp.py` equivalente aos três módulos ITR já existentes) — reaproveitando o mesmo padrão de cache/versão/escala já validado.

**Recomendação: opção B.** Reaproveita a engenharia validada (cache de zip, tratamento de VERSAO, escala de moeda) sem herdar o risco de uma derivação contábil não verificada.

### 3.3 Camada de reconciliação (não substituição silenciosa)

Para cada métrica histórica usada pelo valuation (receita, EBITDA, EBIT, lucro líquido, caixa, dívida bruta, dívida líquida, patrimônio líquido, FCO, CAPEX), por ticker/período:

1. CVM é a fonte de verdade quando disponível e o setor não está na lista de incompatibilidade (COSIF).
2. Quando CVM está indisponível (gap de cobertura, item 1.2.b) ou o setor é COSIF-incompatível, cai para yfinance **com o campo de origem marcado explicitamente** em todo lugar que consome o dado (Visão 360, Comitê, Excel) — nunca silencioso.
3. Quando os dois existem e divergem acima de um limiar (a definir — a amostra sugere que divergência de sinal, como no caso LREN3, é sempre bloqueante; divergência de magnitude pequena como WEGE3 pode ser só exibida como nota), a divergência fica **registrada e visível**, não escondida atrás de uma escolha automática.
4. PETR4 (e qualquer caso análogo) precisa de uma lista de exceções/investigação dedicada antes de confiar cegamente em yfinance como fallback para esse ticker especificamente — fallback automático sem essa lista repete o problema.

### 3.4 Contrato de dado (consistente com o resto do projeto)

Cada métrica histórica passa a carregar: `valor`, `unidade`, `periodo_referencia` (trimestral/acumulado/anual, explícito — nunca implícito), `fonte` (CVM ITR / CVM DFP / yfinance), `data_obtencao`, `versao_cvm` (quando aplicável), `status_confiabilidade`, `limitacao` (quando houver). Mesmo padrão `disponivel`/`motivo`/`fonte` já usado em `saude_dados.py` e nos guards recém-implementados (Etapa 1) — não é um contrato novo, é extensão do que já existe.

### 3.5 O que NÃO fazer nesta etapa

Não migrar o DCF de uma vez para CVM. Não remover yfinance. Não unificar os motores de DCF (isso continua bloqueado até esta integração estar validada, por instrução explícita do Rodrigo).

---

## 4. Plano de testes proposto

- **Reconciliação de períodos**: teste que confirma que ITR trimestral e DFP anual do mesmo ano, para a mesma empresa, produzem receita anual consistente (soma dos 4 trimestres ITR ≈ DFP, dentro de tolerância) — usando dado real de pelo menos 1 empresa, documentando a tolerância aceita.
- **Consistência ITR×DFP**: teste de que a opção B (DFP pra ano fechado, ITR pro corrente) nunca mistura os dois pro mesmo período.
- **Identificação de duplicidade**: teste que o mesmo trimestre não é contado duas vezes quando ITR e DFP se sobrepõem.
- **Consistência balanço×DRE×DFC**: teste cruzado (ex: variação de caixa do DFC bate com a diferença de caixa do balanço entre dois trimestres).
- **Dívida líquida**: teste de reconciliação CVM vs. yfinance com os casos reais já encontrados (WEGE3 deve divergir pouco; um caso tipo LREN3 deve ser sinalizado, não escondido).
- **Conversão de unidade**: teste de regressão para o caso real já resolvido (empresa que muda escala declarada entre períodos).
- **Dados ausentes**: teste que confirma que ausência de CNPJ (JBSS32/MBRF3) e bloqueio COSIF produzem motivo explícito, nunca fallback silencioso pro valuation sem marcação.
- **Reapresentações**: teste que a versão retificadora mais recente é sempre usada, com caso real de empresa que reapresentou.
- **Integridade histórica**: teste que a série anual nunca tem buraco não documentado (todo ano sem dado tem motivo explícito).

---

## 5. Riscos técnicos e contábeis

1. **Derivação de Q4 (se a opção A for escolhida no lugar de B)**: risco de incluir/excluir itens não-recorrentes de forma inconsistente — motivo pelo qual a opção B é a recomendação.
2. **IFRS16/leasing**: suspeita não confirmada como causa da divergência de dívida líquida da LREN3 — precisa de investigação linha a linha antes da reconciliação assumir uma regra geral.
3. **PETR4 e casos análogos**: dependência cega de yfinance como fallback pode reintroduzir o mesmo problema que a integração pretende resolver, se não houver uma lista de exceção.
4. **COSIF (bancos/seguradoras)**: continuam fora do escopo desta integração — qualquer indicador tipo EBITDA/Dívida Líq. para esses setores precisa do mesmo guard que a CVM já tem, replicado nos consumidores que hoje usam yfinance sem essa proteção (achado já confirmado com ITUB4 real).
5. **Cobertura parcial**: tickers sem CNPJ mapeável (JBSS32, MBRF3) e o universo real de tickers cobertos pelo Pregão que ainda não tem dado CVM completo confirmado — risco operacional de "regressão de cobertura" se a integração não tratar esses casos com fallback explícito.

---

## 6. Plano de implementação — PRs independentes propostas

Cada PR com escopo delimitado, testes próprios, sem misturar frentes (conforme regra 11 da missão):

1. **PR A — Leitor DFP** (`data/earnings/cvm_dfp.py` ou equivalente): novo módulo espelhando o padrão já validado dos leitores ITR, só para o dataset DFP anual. Sem conectar a nada ainda — só a capacidade de ler.
2. **PR B — Série anual combinada**: função que combina DFP (ano fechado) + ITR (ano corrente) numa série anual única, com testes de reconciliação de período. Ainda sem conectar ao valuation.
3. **PR C — Contrato de dado com origem/confiabilidade**: adicionar os campos de origem/metodologia/confiabilidade (seção 3.4) aos dados que já existem (CVM e yfinance), sem mudar ainda qual é usado onde — só tornar a origem visível.
4. **PR D — Camada de reconciliação + lista de exceções (PETR4 e análogos)**: implementa a lógica de preferência CVM>yfinance com fallback marcado e divergência visível, isolada, testável independentemente, **sem ainda conectar ao DCF em produção**.
5. **PR E — Conectar o valuation à nova fonte**: só depois das quatro anteriores validadas e aprovadas — este é o PR que de fato muda o que o DCF usa. Maior risco, maior escrutínio, sugerido para rodar em paralelo comparando resultado novo vs. antigo antes de qualquer substituição definitiva.

Nenhuma dessas PRs foi aberta ainda — aguardando aprovação do Rodrigo sobre a direção antes de começar a implementação.

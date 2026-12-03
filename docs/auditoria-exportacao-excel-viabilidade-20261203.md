# Auditoria de viabilidade — exportação/importação Excel (.xlsx) nativa

Data: 2026-12-03
Escopo: Fase 1 (auditoria) da missão "Research & Valuation como plataforma institucional" — frente específica de exportação para Excel nativo (workbook de 10 abas por empresa) e viabilidade de reimportação de premissas editadas.
**Nenhum código foi implementado nesta frente. Este documento é só auditoria + plano**, conforme `CLAUDE.md` da missão.

---

## 1. Estado atual — não existe exportação Excel no projeto

Busca em `data/`, `ui/`, `jobs/` por `openpyxl`, `xlsxwriter`, `to_excel`, `.xlsx`: **zero ocorrências** no código-fonte do projeto (as únicas ocorrências de `.xlsx` no repositório inteiro são em `config.py`, documentando a fonte de dados do ERP/Country Risk Premium do Damodaran — `ctrypremJuly26.xlsx` — que é um arquivo **lido manualmente uma vez** para extrair constantes, não um fluxo de exportação).

Exportação de dados hoje, no projeto, é feita por dois padrões, nenhum dos dois é Excel:

- **CSV simples**: `ui/usuarios_tab.py:296-302` — `st.download_button` com `data=_csv_bytes(linhas)`, `mime="text/csv"`. Texto puro, sem formatação, sem fórmula, sem tipagem de data/número — é literalmente string CSV.
- **PDF editorial**: `ui/morning_call_tab.py:1116-1139`, gerado via `reportlab` (ver `jobs/morning_call_pdf.py` e comentário em `requirements.txt`). Documento de leitura, não planilha — sem células, sem fórmula, não serve de base para o padrão pedido.

Não existe hoje nenhum "CSV disfarçado de Excel" (ex: salvar `.csv` com extensão `.xlsx`) nem geração de workbook real. A frente de exportação Excel começa do zero.

## 2. Biblioteca disponível — confirmado por execução real, não só por requirements.txt

Comando `python -c "import openpyxl"` / `import xlsxwriter` executado no ambiente real deste worktree:

| Lib | Resultado | Versão |
|---|---|---|
| `openpyxl` | **instalado** | 3.1.5 |
| `xlsxwriter` | **NÃO instalado** (`ModuleNotFoundError`) | — |
| `pandas` | instalado | 3.0.6 |

**Achado crítico, não assumir que "openpyxl já está disponível" resolve o problema**: `openpyxl` está presente no ambiente, mas **não está declarado em `requirements.txt`** (`pip show openpyxl` → `Required-by:` vazio — não é dependência transitiva de nada que está no requirements.txt; pandas 3.0.6 suporta engine `openpyxl`/`xlsxwriter` mas não os traz embutidos). O próprio `requirements.txt` documenta no topo que suas versões pinadas "devem reproduzir exatamente este ambiente" via `pip install -r requirements.txt` — isso **não é verdade hoje para Excel**: um ambiente novo (ex: redeploy no Streamlit Community Cloud, que reinstala `requirements.txt` do zero — o mesmo mecanismo que já causou o incidente real do `selectolax` documentado no próprio arquivo) **não teria `openpyxl`**, e qualquer `to_excel`/`openpyxl.Workbook()` quebraria em produção com `ImportError`, mesmo funcionando aqui neste worktree.

**Ação necessária antes de qualquer implementação**: adicionar `openpyxl>=3.1` (writer/reader de `.xlsx`, já testado na versão 3.1.5 presente) ao `requirements.txt`. `xlsxwriter` não é necessário — `openpyxl` sozinho cobre escrita, leitura, estilos, fórmulas e formatos numéricos; não há vantagem concreta em instalar as duas libs para o mesmo formato.

## 3. Fórmulas nativas do Excel — viável, com uma limitação real que precisa ser desenhada desde o início

**Confirmado**: tanto `openpyxl` quanto `xlsxwriter` permitem escrever uma fórmula nativa numa célula — é só atribuir uma string começando com `=` ao valor da célula (ex: `ws["B10"] = "=B5*(1+B6)"`). O arquivo `.xlsx` gerado é XML; a célula fica marcada como fórmula (`<f>`) e o Excel a trata como fórmula de verdade quando abre o arquivo — totalmente equivalente a digitar a fórmula manualmente na planilha. Isso cobre exatamente o caso pedido: WACC numa célula editável, preço-alvo em outra célula referenciando o WACC via fórmula, de forma que editar o WACC no Excel recalcula o preço-alvo sem precisar do Python.

**A limitação real, que precisa ser comunicada e desenhada em qualquer plano de implementação**: nem `openpyxl` nem `xlsxwriter` têm um motor de cálculo. Nenhuma das duas bibliotecas avalia a fórmula — elas só escrevem a string da fórmula no XML. **O Python nunca recalcula nada.** Consequências práticas:

- Se o código escreve só a fórmula (sem valor em cache), a célula fica **sem valor exibível** até o usuário abrir o arquivo no Excel/LibreOffice/Google Sheets e o próprio programa calcular na abertura. No Excel real isso quase sempre acontece automaticamente (recálculo ao abrir é o padrão), então na prática o usuário não percebe — mas ferramentas que só *leem* o `.xlsx` sem abrir numa aplicação com motor de cálculo (outro script Python com `openpyxl.load_workbook(..., data_only=True)`, uma preview no navegador, alguns leitores headless) vão ler a célula como vazia ou com o valor cacheado antigo, nunca o valor "certo" recalculado — porque não existe um valor certo gravado no arquivo até algum motor de cálculo rodar.
- A prática recomendada (e o que este projeto deveria adotar) é **escrever os dois**: a fórmula (atributo que o Excel vai recalcular ao abrir) **e** um valor em cache calculado pelo próprio Python no momento da exportação (o mesmo número que o modelo Python já calculou para gerar o relatório). `openpyxl` suporta isso diretamente — é como o próprio Excel grava o arquivo (toda célula de fórmula tem fórmula + último valor calculado). Sem isso, o arquivo abre com células em branco ou "0" até recalcular, o que pareceria um bug pro Rodrigo.
- Efeito colateral a documentar: o valor em cache **fica estático e pode ficar desatualizado** assim que o usuário edita qualquer premissa — ele só volta a refletir a realidade quando o Excel recalcula (automático na maioria dos casos, mas pode estar desligado nas configurações de "modo de cálculo" de alguém, e aí o valor cacheado antigo fica exibido indefinidamente até F9 manual). Isso não é um bug da nossa implementação, é como todo arquivo `.xlsx` com fórmula funciona — mas precisa constar no plano como ressalva pro usuário final, não como limitação nossa a esconder.

Conclusão da seção: **fórmulas nativas são tecnicamente viáveis** com `openpyxl` para o caso de uso pedido (WACC editável → preço-alvo recalculado), desde que o plano de implementação inclua "escrever valor em cache junto com a fórmula" como requisito, não como detalhe opcional.

## 4. Importação de volta (.xlsx editado → modelo) — trivial tecnicamente, risco está na validação, não na leitura

Ler um `.xlsx` com `openpyxl.load_workbook(caminho, data_only=True)` e navegar até uma célula (`wb["Premissas"]["B6"].value`) é trivial e não tem limitação técnica relevante — é a direção inversa de escrever, e mais simples (não precisa se preocupar com fórmula, só lê o valor, que pode ser o cacheado ou o recalculado, dependendo de `data_only`).

O risco real não está em ler o arquivo, está em **o que fazer com o que foi lido antes de deixar substituir dado real do modelo**. O projeto já tem uma regra operacional forte e documentada (memória do usuário) exatamente sobre isso: nunca escrever dado real sem confirmação explícita, e o incidente real do `ClassificacaoProduto` (2026-11-25, projeto TVB Radar — fix de schema em produção sem checar produção dropou dado real de 6 linhas, só recuperado via point-in-time restore) é o tipo de consequência que uma importação sem validação pode causar aqui também, adaptado ao contexto do PREGÃO: premissa de DCF é dado que alimenta preço-alvo exibido pro usuário — um valor corrompido/mal-digitado na célula errada do Excel, se aceito sem checagem, pode silenciosamente produzir um preço-alvo errado que parece legítimo (não quebra, só mente).

Riscos concretos a tratar no desenho de qualquer importação (nenhum implementado ainda, é lista de requisitos pro plano):

1. **Validação de schema/estrutura** — confirmar que o arquivo enviado é realmente um workbook gerado por este sistema (mesmas abas, mesmos nomes de célula/âncora) antes de tentar ler qualquer valor. Um `.xlsx` qualquer, ou uma versão antiga do template com abas renomeadas, não pode ser lido célula-a-célula por posição fixa sem essa checagem — já teria quebrado em outros incidentes do projeto por esse motivo exato (hardcoded a posição, estrutura mudou).
2. **Validação de tipo e faixa de valor por campo** — WACC precisa ser um número, positivo, numa faixa plausível (ex: 0–50%); crescimento terminal menor que WACC (a mesma regra que `calcular_dcf` já aplica hoje em `data/coordenador_central/dcf.py:73`, ver seção 5); célula de data precisa parsear como data. Valor fora do tipo/faixa esperado é rejeitado, nunca "aproximado" ou aceito com um aviso silencioso.
3. **Confirmação explícita antes de substituir dado real** — mesmo com validação de tipo passando, o padrão do projeto (regra de memória: "nunca deletar/substituir dado real sem confirmação explícita") exige uma tela de diff ("valor atual X → valor novo Y, nas células A, B, C") que o usuário aprove antes de qualquer escrita — nunca um "importar e já substitui" direto.
4. **Rastreabilidade de origem** — se a importação for aceita, o novo valor precisa carregar `fonte_premissas` atualizado (quem editou, quando, de qual arquivo) — o próprio `calcular_dcf` já exige e versiona `fonte_premissas`/`data_base` em todo resultado (ver `data/coordenador_central/dcf.py:36,56`), então a importação não pode quebrar essa rastreabilidade introduzindo um valor sem fonte.
5. **Superfície de ataque de arquivo**: `.xlsx` é um ZIP com XML — `openpyxl.load_workbook` é geralmente seguro (não executa macro, XML sem referência externa por padrão), mas vale explicitamente **nunca habilitar leitura de macros** (`keep_vba`) nem seguir links externos incorporados na planilha recebida de volta do usuário.

Conclusão da seção: importar é **viável e desejável**, mas só como uma segunda fase explícita, depois da exportação — e o plano de implementação dela precisa nascer com os 4 primeiros itens acima como requisito funcional, não como "nice to have" de segurança.

## 5. Mapeamento das 10 abas pedidas → dado real disponível hoje

| # | Aba pedida | Dado real disponível hoje | Fonte no código | Pronto p/ exportar? |
|---|---|---|---|---|
| 1 | Resumo Executivo | `resumo_executivo` (texto), `visao_especialistas`, `divergencias`, `pontos_atencao`, `confianca` | `data/coordenador_central/consolidacao.py:70,86,173,216,297,521` (`consolidar()`) | **Sim** — dado estruturado e versionado (resultado do Comitê). Maior parte é texto/qualitativo, não fórmula — a aba seria sobretudo rótulo+valor, não cálculo. |
| 2 | Dados Históricos | Série de preços OHLCV | `data/prices.py:956` (`obter_historico`) e `:1002` (`obter_historico_intraday`) | **Sim** — série temporal real via yfinance, datas como `datetime`/`date` nativo (precisa confirmar tipo exato na serialização, mas a fonte traz data real, não string). |
| 3 | Indicadores Fundamentalistas | P/L, P/VP, dividend yield, ROE, margens (líquida/operacional/EBITDA), dívida líquida, beta, FCF | `data/prices.py:693` (`obter_indicadores`) + `data/research/comparador.py:500` (`_indicadores_fundamentalistas`, ROE/ROIC "real" com alertas de qualidade) | **Sim** — números reais com fonte declarada (`_FONTE_COLETOR_FUNDAMENTOS = "yfinance (tk.info...)"`, `data/prices.py:564`). |
| 4 | Demonstrações Financeiras | **Parcial/indisponível como tabela numérica.** `data/cvm.py` só traz **metadados e links de documentos** CVM (categoria "Demonstrações Financeiras Intermediárias/Anuais/Adicionais", `data/cvm.py:124-127`, `obter_documentos_cvm` em `:416`) — PDF/ZIP pra baixar e ler, não linha-a-linha de receita/lucro/ativo/passivo estruturado em números. | `data/cvm.py:416` (`obter_documentos_cvm`) — só lista/baixa documento, não extrai DRE/Balanço estruturado | **Depende de fase futura não implementada** — precisaria de um parser de DRE/Balanço (extrair tabela da CVM ou do PDF), que não existe hoje. Sem isso, a aba só poderia listar "links de documentos" em vez de números de receita/lucro por ano — não é o que foi pedido. |
| 5 | Research das Casas | Tabela comparativa por casa (recomendação, preço-alvo, categoria, data), dispersão de preços-alvo, divergência de recomendação, projeções de margem/receita por casa, riscos por casa | `data/research/comparador.py:586` (`comparar_ticker`) + `:660` (`_tabela_comparativa`) + `:221` (`_dispersao_precos_alvo`) + `:317` (`_divergencia_recomendacao`) | **Sim** — esta é a fonte mais rica e já estruturada do projeto para essa aba; dado real com fonte e data por casa. **Confirma explicitamente a regra do projeto**: `recomendacao`/`preco_alvo` só existem depois do resumo por IA das publicações — nunca antes (ver memória "PR #166 Casas de Análise"); a aba precisa herdar essa mesma regra (célula vazia/"indisponível", nunca um valor inventado, quando a casa não publicou). |
| 6 | Premissas do Valuation | `premissas` (wacc, g_terminal, fcf_base, divida_liquida, ações, fonte_premissas, data_base) | `data/coordenador_central/dcf.py:26` (`calcular_dcf`, chave `"premissas"` no retorno, linha ~127) | **Sim** — é literalmente o dict de premissas que já alimenta o DCF hoje; esta é a aba candidata natural a ter células editáveis (ver seção 3). |
| 7 | DCF | Cenários base/otimista/pessimista: FCF projetado, valor presente, valor terminal, VP do terminal, preço-alvo, upside | `data/coordenador_central/dcf.py:86-133` (`cenarios`, dict por `CENARIOS` em `:12`) | **Sim** — estrutura ano-a-ano (5 anos de projeção) e totais já calculados; é o candidato principal pra fórmula nativa WACC→preço-alvo (seção 3). |
| 8 | Cenários | Mesmo dict `cenarios` do DCF (base/otimista/pessimista), já com rótulos (`CENARIOS` em `dcf.py:12`) | `data/coordenador_central/dcf.py:12,86` | **Sim** — mesma fonte da aba 7, só reorganizada lado a lado por cenário em vez de ano a ano. |
| 9 | Sensibilidade | Matriz preço-alvo × (delta WACC, delta crescimento) | `data/coordenador_central/dcf.py:137` (`calcular_sensibilidade_dcf`) — 5×5 por padrão (`passos_wacc`) | **Sim** — já é literalmente uma matriz de sensibilidade; mapeia quase 1:1 pra uma grade de células Excel com WACC nas colunas e crescimento nas linhas (ou vice-versa). |
| 10 | Comparáveis | **Não existe hoje.** Nenhum módulo em `data/` monta múltiplos entre pares do mesmo setor (P/L, EV/EBITDA, P/VP comparado a empresas-pares) — o que existe de "comparação" no projeto é entre **casas de research sobre o mesmo ticker** (aba 5), não entre **empresas-pares do mesmo setor**. `valuation_setorial.py` tem `calcular_pvp_justo_gordon` (P/VP justo via Gordon, pra bancos/financeiras) e `metodo_adequado` (escolhe DCF vs Gordon por setor), mas isso é escolha de método de valuation de uma empresa, não uma tabela de múltiplos entre várias empresas. | — | **Depende de fase futura não implementada** — precisaria de um módulo novo de comparáveis/múltiplos de pares, que a auditoria confirma não existir hoje em `data/`. |

**Resumo da seção**: **8 das 10 abas têm dado real estruturado hoje** o suficiente para popular um workbook sem inventar nada (Resumo Executivo, Dados Históricos, Indicadores Fundamentalistas, Research das Casas, Premissas do Valuation, DCF, Cenários, Sensibilidade). **2 das 10 dependem de fase futura ainda não implementada** (Demonstrações Financeiras como números estruturados de DRE/Balanço, e Comparáveis entre empresas-pares) — nenhuma das duas tem módulo correspondente em `data/` hoje; não é questão de formatação/exportação, é questão de o dado-fonte simplesmente não existir ainda como estrutura numérica.

## 6. Diferenciação visual premissa-editável vs. dado-importado, e fonte+data por célula

Tecnicamente trivial com `openpyxl` (cores de fundo/fonte via `openpyxl.styles.PatternFill`/`Font`, comentário de célula via `openpyxl.comments.Comment` pra guardar fonte+data sem ocupar espaço visual, formatos numéricos nativos via `cell.number_format` — ex: `"R$ #,##0.00"`, `"0.00%"`, `"dd/mm/yyyy"` pra datas reais). Não há limitação de biblioteca aqui — o único trabalho é de design/implementação (decidir a paleta de cores, decidir se fonte+data vai em comentário, célula adjacente, ou aba de metadados) quando a Fase 2 (implementação) começar; a auditoria não identificou nenhum bloqueio técnico nesse ponto.

## 7. Resumo para decisão

- **Lib**: `openpyxl` 3.1.5 já está no ambiente de execução, mas **não está declarada em `requirements.txt`** — precisa ser adicionada antes de qualquer implementação, ou o export quebra em produção (mesmo padrão de risco do incidente `selectolax` já documentado no próprio arquivo). `xlsxwriter` não é necessário.
- **Fórmulas nativas**: viáveis com `openpyxl`. Limitação real: Python só escreve a string da fórmula, nunca recalcula — é obrigatório gravar um valor em cache junto com a fórmula (o mesmo número que o modelo Python já calculou), ou a célula abre vazia/zero até o Excel recalcular.
- **Importação de volta**: tecnicamente trivial de ler; o risco real é de validação e de confirmação explícita antes de substituir dado real — mesma classe de risco que já gerou o incidente real do `ClassificacaoProduto` em outro projeto do Rodrigo, e a mesma regra que ele já aplica ali (nunca substituir dado real sem confirmação explícita) precisa valer aqui.
- **Abas com dado real suficiente hoje**: 8 de 10 (Resumo Executivo, Dados Históricos, Indicadores Fundamentalistas, Research das Casas, Premissas do Valuation, DCF, Cenários, Sensibilidade).
- **Abas que dependem de fase futura ainda não implementada**: 2 de 10 (Demonstrações Financeiras — falta parser de DRE/Balanço estruturado, hoje só há links/metadados de documento CVM; Comparáveis — falta módulo de múltiplos entre empresas-pares do mesmo setor, que não existe em `data/` hoje).

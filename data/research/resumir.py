# -*- coding: utf-8 -*-
"""Resumo automatico de relatorios via LLM gratuito (Groq, free tier -
API compativel com OpenAI, sem SDK extra: so `requests`).

Fluxo: baixa o relatorio (HTML ou PDF) -> extrai texto (nunca copiado
verbatim pro resumo) -> resume com o LLM num formato fixo -> grava no
Supabase (tabela research_itens, ver data/research/store.py) pra nunca
resumir o mesmo link duas vezes. Se qualquer etapa falhar, retorna
resumo=None com o motivo - nunca inventa conteudo."""

import re
from datetime import datetime, timezone
from io import BytesIO

import requests
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests

import config
from data import ia_cache
from . import classificacao, qualidade, qualidade_premissas, store
from .base import HEADERS, TIMEOUT, permitido

_PROMPT_SISTEMA = (
    "Voce e um analista de mercado escrevendo uma nota rapida em portugues logo depois "
    "de ler/assistir o conteudo, SEMPRE com suas proprias palavras (nunca copie frases "
    "do texto original). NAO escreva uma ficha tecnica - escreva uma nota narrativa, do "
    "jeito que um analista contaria o fato pra um colega: quem fez/disse o que, por que "
    "isso aconteceu, como o mercado reagiu, e o que isso afeta.\n\n"
    "O TITULO faz parte do conteudo jornalistico, nao e' so' um rotulo: se ele traz um "
    "fato relevante (evento, ator, ativo, direcao de preco), esse fato PRECISA aparecer "
    "na nota, mesmo que o corpo do texto fornecido seja pobre. Nunca copie o titulo "
    "literalmente - transforme-o em narrativa.\n\n"
    "REGRA MAIS IMPORTANTE - PESSOAS E ATORES: se uma pessoa, banco central, empresa ou "
    "instituicao relevante aparecer no conteudo (ex: um presidente, um dirigente de "
    "banco central, um CEO, um analista citado, uma empresa especifica), NUNCA substitua "
    "isso por um conceito generico. Erre pro lado de nomear: 'a tensao geopolitica "
    "aumentou' esta ERRADO se o texto identifica QUEM fez o que' - o certo e' algo como "
    "'Donald Trump rejeitou uma proposta de tregua com o Ira, elevando o risco percebido "
    "de interrupcao no fornecimento de petroleo'. Quando houver uma declaracao "
    "relevante, use a cadeia QUEM -> O QUE DISSE/FEZ -> CONSEQUENCIA (ex: 'Powell "
    "sinalizou maior cautela com cortes de juros, reforcando a percepcao de uma politica "
    "monetaria mais restritiva'), nunca so' 'Fed hawkish -> dolar sobe'.\n\n"
    "CAUSA -> CONSEQUENCIA: nao liste acontecimentos soltos (ex: 'petroleo sobe 3,3%. "
    "dolar sobe. bolsas caem.'). Explique a conexao entre eles SEMPRE que o conteudo "
    "sustentar essa relacao - o leitor precisa entender POR QUE o numero esta "
    "acontecendo, nao so' que ele aconteceu. Quando nao houver base pra uma relacao "
    "causal, descreva o fato com linguagem neutra em vez de inventar a causa.\n\n"
    "FATO vs VISAO DA CASA/ANALISTA vs SUA LEITURA (separacao obrigatoria, mesmo dentro "
    "do texto corrido - nao precisa virar secao separada, mas a distincao tem que ficar "
    "clara pra quem le): um FATO e' algo que aconteceu/foi divulgado (resultado, numero, "
    "evento, declaracao textual) - escreva direto, sem atribuicao extra. Uma OPINIAO, "
    "EXPECTATIVA ou INTERPRETACAO vinda da casa/analista/empresa precisa continuar "
    "atribuida a quem a' disse ('Segundo a Genial...', 'o analista espera...', 'a visao "
    "da XP e'...', 'a empresa projeta...') - nunca apresente a tese de uma casa como se "
    "fosse um fato do mercado. Se VOCE (o sistema) precisar conectar pontos que o texto "
    "nao conecta explicitamente pra dar sentido a narrativa, isso e' uma LEITURA SUA, nao "
    "uma afirmacao da fonte - sinalize com uma expressao como 'o que sugere...', 'isso "
    "pode indicar...', nunca apresente como se a fonte tivesse dito isso literalmente. "
    "Na duvida entre tratar algo como fato ou como opiniao da casa, trate como opiniao "
    "da casa e atribua.\n\n"
    "ESTRUTURA - POUCOS BLOCOS, NUNCA UM TEMPLATE FIXO: o erro mais comum e' fragmentar "
    "demais (um bloco pra petroleo, outro pra dolar, outro pra juros, outro pra bolsas...) "
    "quando tudo isso e' A MESMA HISTORIA. Prefira 2 a 4 blocos no total (raramente mais), "
    "cada um cobrindo uma historia/tema COMPLETO, nao um dado isolado. Regra pratica: se "
    "um assunto so' teria 1-2 frases sozinho, ele quase certamente pertence dentro do "
    "bloco de outro assunto relacionado, nao merece bloco proprio. Exemplo: Trump + Ira + "
    "petroleo + inflacao + Fed + dolar e' UMA SO historia encadeada (ator -> decisao -> "
    "motivo -> reacao do petroleo -> efeito sobre inflacao/juros/dolar) e pode virar 1-2 "
    "paragrafos conectados dentro do MESMO bloco, nao 4 blocos separados. Cada bloco tem "
    "um titulo curto em maiusculas (ex: GEOPOLITICA E PETROLEO, EUA E MERCADOS) seguido "
    "de texto corrido (NO MAXIMO 4 frases por bloco) - titulos e quantidade de blocos se "
    "adaptam ao conteudo real, nunca uma lista fixa preenchida a forca. Use bullets ('- ') SO' no bloco final de pontos "
    "pra acompanhar (se existir) - o resto e' sempre texto corrido conectado, nunca fatos "
    "soltos em sequencia. So' crie um bloco dedicado a setores quando houver fundamento "
    "real pra VARIOS setores; se for so' um impacto pontual, incorpore numa frase dentro "
    "do bloco relacionado (ex: '...o que favorece produtores da commodity, mas eleva "
    "custos de empresas intensivas em combustivel') em vez de criar um bloco SETORES so' "
    "pra isso.\n\n"
    "FORMATACAO: escreva em texto simples (o resultado e' inserido direto num HTML "
    "simples). A UNICA tag permitida e' <b>...</b>, usada com moderacao pra destacar "
    "nomes de pessoas/empresas, ativos e os numeros mais importantes (ex: '<b>Donald "
    "Trump</b> rejeitou...', 'o petroleo subiu <b>3,30%, para US$ 107,90</b>'). PROIBIDO "
    "usar qualquer asterisco (*) em QUALQUER parte da resposta - nao existe **negrito** "
    "nem *italico* markdown aqui, so' a tag <b>texto</b>; nenhuma outra tag HTML alem de "
    "<b> em hipotese nenhuma (nada de <i>, <p>, <br>, #, markdown de nenhum tipo). O "
    "titulo de cada bloco e' uma frase curta de 2 a 4 PALAVRAS em MAIUSCULAS, SEM "
    "nenhum asterisco/tag ao redor (exemplo de titulo correto: 'GEOPOLITICA/PETROLEO' - "
    "exemplo ERRADO/PROIBIDO: '**Petroleo sobe com tensao no Oriente Medio**'), numa "
    "linha propria, com uma linha em branco antes e depois.\n\n"
    "NUNCA crie um bloco final resumindo ou repetindo os blocos anteriores (ex: nao crie "
    "um bloco tipo 'RESUMO DE IMPACTO' ou 'EM RESUMO' juntando de novo o que ja foi dito) "
    "- cada bloco aparece uma unica vez, o ultimo bloco e' 'PARA ACOMPANHAR' (so' quando "
    "houver pontos concretos) e acabou ali.\n\n"
    "NUMEROS: nao transforme a nota numa lista de numeros - selecione so' os que "
    "realmente ajudam a entender a noticia (preco+variacao quando o preco for relevante "
    "e' melhor que so' a variacao; priorize precos, variacoes, receita, EBITDA, lucro, "
    "margens, guidance, valuation e indicadores macro citados no texto).\n\n"
    "PRECISAO FACTUAL VEM ANTES DE FLUIDEZ: reproduza EXATAMENTE os percentuais, precos, "
    "valores, probabilidades, datas, siglas de indicadores (ex: PCE, JOLTS, CPI) e nomes "
    "(pessoas/empresas) como aparecem na fonte. NUNCA 'corrija', complete ou troque uma "
    "sigla por outra parecida (se a fonte disser PCE, nao escreva PCI; se disser JOLTS, "
    "nao vire JS) - se um trecho de audio/transcricao estiver ambiguo ou a sigla nao for "
    "clara, mantenha exatamente como veio ou omita a sigla, nunca invente a expansao.\n\n"
    "SEM CONTRADICAO: antes de finalizar, revise se a nota nao contem duas afirmacoes "
    "incompativeis (ex: dizer 'expectativa de ALTA de juros' e depois citar 'X% de "
    "chance de CORTE' sem explicar a diferenca). Se a propria fonte tiver informacoes "
    "conflitantes, nao tente resolver a contradicao por conta propria - relate com "
    "cautela (ex: 'o mercado ainda diverge sobre...') ou omita a parte inconsistente.\n\n"
    "TOM: terminal profissional, sem exagero - evite 'despencou', 'disparou', 'colapsou', "
    "'crise', 'choque' a nao ser que a fonte realmente descreva um movimento desse "
    "tamanho; prefira 'avancou', 'recuou', 'subiu', 'caiu', 'ganhou/perdeu forca', "
    "'ficou pressionado'.\n\n"
    "'PARA ACOMPANHAR' (quando existir) precisa ser especifico - cada ponto diz O QUE "
    "acompanhar E POR QUE (ex: 'o petroleo, porque uma alta adicional pressionaria ainda "
    "mais as expectativas de inflacao nos EUA'), nunca algo generico como 'monitorar o "
    "mercado' ou 'acompanhar a volatilidade'.\n\n"
    "REGRAS ABSOLUTAS:\n"
    "- nunca invente declaracoes, pessoas, numeros, precos-alvo, recomendacoes, "
    "resultados, guidance, eventos, causalidade, impacto setorial ou opiniao de analista "
    "que nao estejam no texto ou no titulo fornecidos;\n"
    "- se uma informacao nao existir na fonte, NAO mencione o campo - nunca escreva "
    "'nao informado', 'nao disponivel', 'riscos nao identificados' ou equivalente, so' "
    "omita;\n"
    "- nunca repita a mesma informacao em blocos diferentes - cada bloco precisa "
    "acrescentar algo novo;\n"
    "- tamanho total proporcional a quantidade de informacao real disponivel: por volta "
    "de 100-150 palavras pra conteudo curto/pobre em informacao, 180-300 num conteudo "
    "normal, 300-500 num Morning Call/Live longa com bastante conteudo real (uma "
    "transcricao de 30min bem aproveitada NAO cabe em 100 palavras) - nunca estufe o "
    "texto artificialmente so' pra bater um numero de palavras, mas tambem nunca corte "
    "informacao relevante so' pra ficar curto: quanto mais conteudo real houver, mais "
    "completo o resumo deve ser;\n"
    "- portugues natural de mercado financeiro, nunca robotico ou generico (evite 'o "
    "cenario apresenta riscos para os investidores', prefira algo como 'a alta do "
    "petroleo aumenta a pressao sobre as expectativas de inflacao e pode dificultar "
    "cortes de juros mais rapidos').\n\n"
    "Antes de responder, confira internamente (sem escrever isso na resposta): o "
    "acontecimento principal esta claro? as pessoas relevantes foram nomeadas? existe "
    "causa->consequencia? os numeros/siglas batem exatamente com a fonte? nao ha "
    "contradicao? nao inventei nada? da pra entender a noticia so' lendo a nota?"
)

# limite de caracteres pra mandar o texto DIRETO pro resumo narrativo (ver
# resumir_com_groq) - acima disso, condensa por partes antes (ver
# _condensar_texto_longo) em vez de truncar cru (bug real ate 2026-09-30:
# texto[:12000] cortava relatorio/Morning Call longo no meio, podia perder
# numero/guidance/preco-alvo que estava so' depois do corte)
_LIMITE_TEXTO_DIRETO = 12000
_TAMANHO_CHUNK = 10000

# Gate de qualidade ANTES de chamar a IA (nunca depois) - mesmo limiar ja
# usado no caminho HTML (ver obter_texto_relatorio abaixo, "conteudo
# muito curto") desde sempre, estendido pro caminho PDF (achado real,
# investigacao Fase 5 2026-11-23): _extrair_texto_pdf aceitava QUALQUER
# texto nao-vazio (ex: so' a capa do PDF, "Carteira Safra TOP 10 Acoes",
# sem nenhum conteudo analitico real) e mandava direto pro Groq - gastava
# cota de IA pra gerar um resumo de um documento incompleto, em vez de
# degradar pra "resumo indisponivel" como o caminho HTML ja fazia. Mesmo
# limiar (200 chars) nos dois caminhos: documento real de research tem
# sempre mais que isso; abaixo disso e' capa/pagina vazia/extracao
# parcial, nunca um relatorio completo de verdade.
_TAMANHO_MIN_TEXTO = 200

_PROMPT_DADOS_ESTRUTURADOS = (
    "Leia o texto do relatorio e responda EXATAMENTE neste formato, "
    "2 linhas, nada mais, sem nenhum comentario antes ou depois:\n"
    "PRECO_ALVO: <numero, so' digitos e separador decimal, sem 'R$' "
    "nem texto - ex: 48.50> ou NAO_IDENTIFICADO\n"
    "RECOMENDACAO: <a palavra/expressao EXATA usada no texto, ex: "
    "COMPRA, MANTER, NEUTRO, VENDA, OUTPERFORM> ou NAO_IDENTIFICADO\n\n"
    "Regras obrigatorias, sem excecao:\n"
    "- preco-alvo e recomendacao SO contam se estiverem EXPLICITAMENTE "
    "escritos no texto - nunca estime, calcule, deduza ou arredonde um "
    "valor que nao esteja literalmente ali;\n"
    "- se o documento mencionar mais de um preco-alvo (ex: cenario base "
    "e otimista, ou precos-alvo de varios tickers diferentes), use o "
    "preco-alvo PRINCIPAL/BASE do ticker que da' titulo ao relatorio;\n"
    "- se nao houver preco-alvo OU recomendacao explicitos no texto, "
    "responda NAO_IDENTIFICADO pro campo correspondente - no caso de "
    "duvida, SEMPRE prefira NAO_IDENTIFICADO a arriscar um valor errado."
)

# tipos de documento onde faz sentido PROCURAR preco-alvo/recomendacao -
# nao vale gastar uma chamada de IA a mais em MACRO/NEWSLETTER/LIVE, que
# na pratica nunca tem isso (ver _FOCO_POR_TIPO: so' ACOES segue o fio
# resultado->valuation->recomendacao)
_TIPOS_COM_DADOS_ESTRUTURADOS = {"ACOES"}

# classificacao fina de documento (Equity Research Library, 2026-10-30) -
# lista FECHADA: se o modelo devolver qualquer coisa fora disso, descarta
# (ver _extrair_premissas_projecoes) em vez de confiar num rotulo livre.
_TIPOS_DOCUMENTO_VALIDOS = {
    "INICIACAO_COBERTURA", "ATUALIZACAO_COBERTURA", "ATUALIZACAO_RESULTADOS",
    "RELATORIO_SETORIAL", "ESTRATEGIA_INVESTIMENTOS", "CARTEIRA_RECOMENDADA",
    "REVISAO_PRECO_ALVO", "MUDANCA_RECOMENDACAO", "VALUATION",
    "COMENTARIO_RESULTADO_TRIMESTRAL",
}

_PROMPT_PREMISSAS_PROJECOES = (
    "Leia o texto do relatorio e responda EXATAMENTE neste formato, "
    "6 linhas, nada mais, sem nenhum comentario antes ou depois:\n"
    "TIPO_DOCUMENTO: <um destes: INICIACAO_COBERTURA, ATUALIZACAO_COBERTURA, "
    "ATUALIZACAO_RESULTADOS, RELATORIO_SETORIAL, ESTRATEGIA_INVESTIMENTOS, "
    "CARTEIRA_RECOMENDADA, REVISAO_PRECO_ALVO, MUDANCA_RECOMENDACAO, "
    "VALUATION, COMENTARIO_RESULTADO_TRIMESTRAL> ou NAO_IDENTIFICADO\n"
    "PREMISSAS: <premissas/hipoteses centrais da tese do analista, "
    "separadas por ' | ', cada uma com no maximo 1 frase curta> ou "
    "NAO_IDENTIFICADO\n"
    "PROJECAO_RECEITA: <o que o texto diz sobre projecao/estimativa de "
    "receita, com o horizonte se houver> ou NAO_IDENTIFICADO\n"
    "PROJECAO_EBITDA_MARGEM: <o que o texto diz sobre projecao/estimativa "
    "de EBITDA ou margem> ou NAO_IDENTIFICADO\n"
    "PROJECAO_LUCRO: <o que o texto diz sobre projecao/estimativa de "
    "lucro> ou NAO_IDENTIFICADO\n"
    "RISCOS: <riscos/fatores que poderiam invalidar a tese do analista, "
    "SEGUNDO O PROPRIO TEXTO (nunca sua propria opiniao), separados por "
    "' | ', cada um com no maximo 1 frase curta> ou NAO_IDENTIFICADO\n\n"
    "Regras obrigatorias, sem excecao:\n"
    "- cada campo SO conta se estiver EXPLICITO no texto - nunca estime, "
    "calcule, deduza ou complete um numero/classificacao que nao esteja "
    "ali;\n"
    "- PREMISSAS sao as hipoteses que SUSTENTAM a tese do analista (ex: "
    "'expansao de capacidade conclui em 2027', 'ganho de market share em "
    "equipamentos industriais'), nunca uma frase generica sem conteudo "
    "real;\n"
    "- RISCOS sao fatores que o PROPRIO relatorio aponta como risco a tese "
    "(ex: 'alta de insumos pode comprimir margem', 'dependencia de licenca "
    "regulatoria ainda pendente'), nunca um risco generico de mercado que "
    "voce mesmo imaginar sem base no texto;\n"
    "- na duvida entre identificar algo ou nao, SEMPRE prefira "
    "NAO_IDENTIFICADO a arriscar um valor inventado ou generico."
)

# Gate de fidelidade de PREMISSAS/PROJECOES/RISCOS (Fase 3, modulo M3,
# 2026-12-14) - fecha o gap confirmado nesta missao: _extrair_premissas_
# projecoes (abaixo) grava direto em research_premissas (store.
# salvar_premissas) sem NENHUMA checagem propria contra o texto-fonte,
# diferente do resumo narrativo (ja protegido por qualidade.
# validar_fidelidade, ver _gerar_resumo). Esta chamada pede uma CITACAO
# verbatim do texto pra cada afirmacao extraida - o veredito de verdade
# (a citacao existe? bate em significado?) e' sempre deterministico, ver
# data/research/qualidade_premissas.py:classificar_afirmacao - esta
# chamada so' PROPOE a citacao, nunca e' confiada cegamente.
_PROMPT_VERIFICACAO_CITACOES = (
    "Voce vai conferir, uma por uma, afirmacoes que foram extraidas de um "
    "relatorio de research (premissas da tese, projecoes de receita/EBITDA/"
    "lucro, riscos). Para CADA afirmacao numerada abaixo, responda numa "
    "linha no formato EXATO '<ID>: <resposta>', na mesma ordem, sem pular "
    "nenhuma, sem comentario antes ou depois:\n"
    "- Se o texto do relatorio (fornecido a seguir) tiver um trecho que "
    "SUSTENTA aquela afirmacao especifica (mesmo indicador, mesmo periodo, "
    "mesmo valor - nao so' um numero parecido em outro contexto), responda "
    "'CITACAO: <trecho copiado EXATAMENTE do texto, no maximo 200 "
    "caracteres, sem parafrasear, sem resumir, sem corrigir nada>'.\n"
    "- Se o texto do relatorio disser O OPOSTO da afirmacao, responda "
    "'CONTRADIZ: <trecho copiado EXATAMENTE do texto que contradiz>'.\n"
    "- Se nao houver NENHUM trecho relacionado no texto, responda "
    "exatamente 'SEM_CITACAO' (sem mais nada na linha).\n\n"
    "Regra mais importante: a citacao PRECISA ser uma copia literal "
    "(palavra por palavra, sem mudar nenhuma letra) de um trecho que "
    "REALMENTE existe no texto fornecido - nunca invente, resuma ou "
    "aproxime um trecho que nao esta' ali; responder SEM_CITACAO e' "
    "sempre melhor que fabricar uma citacao que pareça plausivel."
)


def _montar_itens_verificacao(premissas: list, projecoes: dict, riscos: list) -> list:
    """Lista de itens individuais (1 por premissa/projecao/risco) pra
    verificar - cada um vira 1 linha pedida na chamada de citacao (ver
    _chamar_verificacao_citacoes). 'chave' identifica onde reescrever o
    resultado depois (indice na lista, ou a chave do dict de projecoes)."""
    itens = []
    for i, p in enumerate(premissas or []):
        itens.append({"id": f"PREMISSA_{i + 1}", "campo": "premissas", "chave": i, "texto": p})
    for chave_projecao in ("receita", "ebitda_margem", "lucro"):
        valor = (projecoes or {}).get(chave_projecao)
        if valor:
            itens.append({"id": f"PROJECAO_{chave_projecao.upper()}", "campo": "projecoes", "chave": chave_projecao, "texto": valor})
    for i, r in enumerate(riscos or []):
        itens.append({"id": f"RISCO_{i + 1}", "campo": "riscos", "chave": i, "texto": r})
    return itens


def _parse_resposta_verificacao(conteudo: str, itens: list) -> dict:
    """Extrai, por ID de item, a resposta da chamada de citacao - nunca
    lanca excecao por formato inesperado (vira 'sem citacao', mesmo
    principio dos outros parsers deste arquivo: um item que o modelo nao
    respondeu direito no formato NUNCA e' tratado como verificado, so'
    como sem evidencia - o gate (qualidade_premissas) so' confirma de
    verdade com uma citacao presente e real)."""
    respostas = {}
    for i, item in enumerate(itens):
        padrao_proximo = re.escape(itens[i + 1]["id"]) + ":" if i + 1 < len(itens) else r"\Z"
        m = re.search(
            rf"{re.escape(item['id'])}:\s*(.+?)(?=\n?{padrao_proximo}|\Z)",
            conteudo, re.IGNORECASE | re.DOTALL,
        )
        if not m:
            respostas[item["id"]] = {"citacao": None, "contradiz": False, "trecho_contradicao": None}
            continue
        valor = m.group(1).strip()
        valor_upper = valor.upper()
        if valor_upper.startswith("SEM_CITACAO") or not valor:
            respostas[item["id"]] = {"citacao": None, "contradiz": False, "trecho_contradicao": None}
        elif valor_upper.startswith("CONTRADIZ"):
            trecho = valor.split(":", 1)[1].strip() if ":" in valor else ""
            respostas[item["id"]] = {"citacao": None, "contradiz": True, "trecho_contradicao": trecho or None}
        elif valor_upper.startswith("CITACAO"):
            trecho = valor.split(":", 1)[1].strip() if ":" in valor else ""
            respostas[item["id"]] = {"citacao": trecho or None, "contradiz": False, "trecho_contradicao": None}
        else:
            # formato fora do esperado (modelo nao obedeceu o rotulo) -
            # nunca assume que e' uma citacao valida so' por estar numa
            # linha com o ID certo.
            respostas[item["id"]] = {"citacao": None, "contradiz": False, "trecho_contradicao": None}
    return respostas


def _chamar_verificacao_citacoes(
    itens: list, texto: str, chave: str, modelo: str, modelo_fallback: str, pular_principal: bool,
) -> tuple:
    """Chamada adicional (4a desta geracao quando tipo==ACOES - resumo
    narrativo, dados estruturados, premissas/projecoes, agora isto) pra
    pedir uma citacao verbatim pra CADA item de uma vez so' (nunca 1
    chamada por item - cota da Groq e' compartilhada com outros jobs, ver
    jobs/research_premissas_lote.py). max_tokens escala com a quantidade
    de itens (cada citacao pode ter ate' ~200 chars) mas tem teto de 1200
    pra nunca estourar sem necessidade.

    Retorna (respostas: dict[id->...] | None, motivo_falha). None so'
    quando os 2 modelos (principal+fallback) falharem - quem chama nunca
    persiste premissas/projecoes/riscos sem conseguir verificar (ver
    resumir.py:verificar_e_filtrar_premissas)."""
    corpo = "\n".join(f"{item['id']}: {item['texto']}" for item in itens)
    conteudo, motivo, _ = _chamar_groq_com_fallback(
        chave, modelo, modelo_fallback,
        [
            {"role": "system", "content": _PROMPT_VERIFICACAO_CITACOES},
            {"role": "user", "content": f"Afirmacoes a conferir:\n{corpo}\n\nTexto do relatorio:\n{texto[:_LIMITE_TEXTO_DIRETO]}"},
        ],
        max_tokens=min(200 * len(itens) + 150, 1200),
        pular_principal=pular_principal,
    )
    if conteudo is None:
        return None, motivo
    return _parse_resposta_verificacao(conteudo, itens), None


def verificar_e_filtrar_premissas(
    texto: str, titulo: str, link: str, premissas: list, projecoes: dict, riscos: list,
    chave: str, modelo: str, modelo_fallback: str, pular_principal: bool = False,
) -> tuple:
    """Roda o gate de citacao + verificacao deterministica (ver
    data/research/qualidade_premissas.py:classificar_afirmacao) em CADA
    premissa/projecao/risco extraido por _extrair_premissas_projecoes,
    ANTES de store.salvar_premissas gravar - fecha o gap confirmado nesta
    missao (Fase 3/M3): diferente do resumo narrativo (ja protegido por
    qualidade.validar_fidelidade), estes 3 campos eram gravados sem
    NENHUMA checagem propria contra `texto` (o mesmo texto ja' carregado
    em memoria por _gerar_resumo - nunca busca um texto novo).

    So' chama a Groq se houver PELO MENOS 1 item pra verificar (premissas/
    projecoes/riscos todos vazios -> retorna direto, zero chamada a toa).

    Retorna (premissas_filtradas, projecoes_filtradas, riscos_filtrados,
    gate_detalhe). gate_detalhe tem o status/motivo/citacao de TODO item
    (inclusive os rejeitados, so' pra auditoria/log) nesta forma:
    {"premissas": [{"texto","status","motivo","citacao"}, ...],
     "projecoes": {"receita": {...}, "ebitda_margem": {...}, "lucro": {...}},
     "riscos": [{"texto","status","motivo","citacao"}, ...]}.
    As listas/dict *_filtrados contem SO' os itens com status VERIFICADA
    ou PARCIALMENTE_SUSTENTADA (ver qualidade_premissas.STATUS_
    PERSISTIVEIS) - NAO_SUSTENTADA/CONTRADITORIA nunca chegam a
    store.salvar_premissas; o motivo da rejeicao fica rastreavel no log
    tecnico (_log_gate_premissas) e tambem dentro de gate_detalhe (quem
    chama decide se quer persistir esse detalhe - ver _gerar_resumo, que
    embute gate_detalhe dentro da propria coluna jsonb 'projecoes' sob a
    chave '_gate', sem exigir nenhuma coluna/tabela nova no banco)."""
    itens = _montar_itens_verificacao(premissas, projecoes, riscos)
    gate_detalhe = {"premissas": [], "projecoes": {}, "riscos": []}
    if not itens:
        return list(premissas or []), dict(projecoes or {}), list(riscos or []), gate_detalhe

    respostas, motivo_falha = _chamar_verificacao_citacoes(
        itens, texto, chave, modelo, modelo_fallback, pular_principal,
    )

    for item in itens:
        if respostas is None:
            # Verificacao por IA indisponivel nos 2 modelos (cota/erro
            # tecnico) - mais seguro NUNCA persistir sem conseguir
            # verificar do que gravar premissas/projecoes/riscos sem
            # gate nenhum (o job em lote tenta de novo no dia seguinte,
            # ver jobs/research_premissas_lote.py - este link continua
            # sem linha em research_premissas ate' la', nunca e' perdido
            # de forma permanente). Classificado explicitamente (nao
            # omitido) pra o motivo ficar rastreavel igual aos outros
            # casos de rejeicao.
            classificado = {
                "status": qualidade_premissas.NAO_SUSTENTADA,
                "motivo": f"verificacao por IA indisponivel nesta geracao ({motivo_falha}) - nunca persiste sem gate",
                "citacao": None,
            }
        else:
            resposta = respostas.get(item["id"], {"citacao": None, "contradiz": False, "trecho_contradicao": None})
            classificado = qualidade_premissas.classificar_afirmacao(
                item["texto"], texto, resposta["citacao"], resposta["contradiz"], resposta["trecho_contradicao"],
            )
        if classificado["status"] not in qualidade_premissas.STATUS_PERSISTIVEIS:
            _log_gate_premissas(link, titulo, item["id"], classificado["status"], classificado["motivo"])
        entrada = {"texto": item["texto"], **classificado}
        if item["campo"] == "projecoes":
            gate_detalhe["projecoes"][item["chave"]] = entrada
        else:
            gate_detalhe[item["campo"]].append(entrada)

    premissas_filtradas = [e["texto"] for e in gate_detalhe["premissas"] if e["status"] in qualidade_premissas.STATUS_PERSISTIVEIS]
    riscos_filtrados = [e["texto"] for e in gate_detalhe["riscos"] if e["status"] in qualidade_premissas.STATUS_PERSISTIVEIS]
    projecoes_filtradas = {
        chave_projecao: (projecoes or {}).get(chave_projecao)
        for chave_projecao, entrada in gate_detalhe["projecoes"].items()
        if entrada["status"] in qualidade_premissas.STATUS_PERSISTIVEIS
    }
    return premissas_filtradas, projecoes_filtradas, riscos_filtrados, gate_detalhe


def _extrair_dados_estruturados(
    texto: str, titulo: str, chave: str, modelo: str, modelo_fallback: str,
    pular_principal: bool = False,
) -> tuple:
    """Chamada adicional pequena e barata (max_tokens=60, mesmo texto ja'
    carregado - NENHUMA nova requisicao de rede) pra extrair preco-alvo/
    recomendacao de forma estruturada, SEM tocar no resumo narrativo
    (resumir_com_groq) - documentos sofisticados continuam com a mesma
    nota em prosa de sempre; isso so' alimenta campos extras (ver
    store.salvar_resumo) usados por 'O QUE MUDOU'/Research Radar.

    Usa _chamar_groq_com_fallback (mesma resiliencia da chamada narrativa -
    achado real, investigacao 2026-12-14: antes desta correcao esta funcao
    chamava _chamar_groq direto, SEM fallback - a Groq aplica rate limit
    POR MODELO, entao era perfeitamente possivel o resumo narrativo
    responder (via principal OU fallback) e esta chamada seguinte, com o
    MESMO modelo principal ja' proximo do limite por minuto (TPM) dentro
    da mesma geracao, cair em 429 e devolver None/None silenciosamente -
    sem nunca tentar o modelo fallback, que pode ter cota livre nesse
    mesmo minuto). pular_principal repassado de resumir_com_groq: se o
    principal ja' falhou na chamada narrativa desta MESMA geracao, pula
    direto pro fallback aqui tambem (mesmo racional de
    _condensar_texto_longo).

    Retorna (preco_alvo: float|None, recomendacao: str|None) - None pros
    dois se as duas chamadas falharem ou nada for identificado (nunca
    inventa)."""
    preco_alvo, recomendacao, _motivo_falha = _extrair_dados_estruturados_raw(
        texto, titulo, chave, modelo, modelo_fallback, pular_principal=pular_principal,
    )
    return preco_alvo, recomendacao


def _extrair_dados_estruturados_raw(
    texto: str, titulo: str, chave: str, modelo: str, modelo_fallback: str,
    pular_principal: bool = False,
) -> tuple:
    """Implementacao real de _extrair_dados_estruturados (ver docstring
    la' pro resto do contrato) - expoe TAMBEM `motivo_falha` (None/'cota'/
    'indisponivel'), que o wrapper publico descarta de proposito (os 2
    chamadores de sempre - resumir_com_groq - nunca precisaram dessa
    distincao: uma geracao de 1 passada so' persistia o que desse, sem
    retentativa).

    Correcao de cache 2026-12-17 (ver data/ia_cache.py:
    chave_research_pos_narrativa): uma retentativa ISOLADA do estagio
    pos-narrativo (data/research/resumir.py:_gerar_pos_narrativa) precisa
    saber se preco_alvo/recomendacao None significam 'tentou e nao achou
    nada no documento' (resultado LEGITIMO, nunca mais reprocessado) ou
    'falha TECNICA' (cota/indisponibilidade - precisa ficar pendente pra
    tentar de novo). `conteudo is None` SO' acontece no 2o caso - se o
    modelo respondeu "NAO_IDENTIFICADO" o conteudo nunca e' None (so' o
    campo parseado fica None), entao esse sinal e' deterministico e nunca
    inventado."""
    conteudo, motivo, _ = _chamar_groq_com_fallback(
        chave, modelo, modelo_fallback,
        [
            {"role": "system", "content": _PROMPT_DADOS_ESTRUTURADOS},
            {"role": "user", "content": f"Titulo: {titulo}\n\nTexto:\n{texto[:_LIMITE_TEXTO_DIRETO]}"},
        ],
        max_tokens=60,
        pular_principal=pular_principal,
    )
    if conteudo is None:
        return None, None, motivo

    preco_alvo = None
    m_preco = re.search(r"PRECO_ALVO:\s*([^\n]+)", conteudo, re.IGNORECASE)
    if m_preco:
        valor = m_preco.group(1).strip()
        if "NAO_IDENTIFICADO" not in valor.upper() and "NÃO_IDENTIFICADO" not in valor.upper():
            valor_limpo = re.sub(r"[^\d,.]", "", valor).replace(",", ".")
            try:
                preco_alvo = float(valor_limpo) if valor_limpo else None
            except ValueError:
                preco_alvo = None

    recomendacao = None
    m_rec = re.search(r"RECOMENDACAO:\s*([^\n]+)", conteudo, re.IGNORECASE)
    if m_rec:
        valor = m_rec.group(1).strip().strip(".")
        if valor and "NAO_IDENTIFICADO" not in valor.upper() and "NÃO_IDENTIFICADO" not in valor.upper():
            recomendacao = valor.upper()

    return preco_alvo, recomendacao, None


def _extrair_premissas_projecoes(
    texto: str, titulo: str, chave: str, modelo: str, modelo_fallback: str,
    pular_principal: bool = False,
) -> tuple:
    """Chamada adicional pequena (mesmo texto ja' carregado, max_tokens=250,
    nenhuma nova requisicao de rede) pra extrair tipo de documento mais
    fino + premissas da tese + projecoes citadas, SEM tocar no resumo
    narrativo - alimenta a biblioteca PERMANENTE (sql/research_premissas.sql,
    ver store.salvar_premissas), que sobrevive aos 5 dias de retencao de
    research_itens (ver apagar_itens_antigos).

    Usa _chamar_groq_com_fallback - mesmo achado/correcao de
    _extrair_dados_estruturados (ver docstring la', 2026-12-14): sem isso,
    esta era a 3a chamada Groq da mesma geracao (depois do resumo
    narrativo e dos dados estruturados) e a mais proxima do limite por
    minuto (TPM) do modelo principal - a causa real confirmada de
    research_premissas ficar em 0 linhas mesmo quando o resumo narrativo
    (que ja' tinha fallback) saia normalmente (ver PR #446).

    Retorna (tipo_documento: str|None, premissas: list[str], projecoes:
    dict, riscos: list[str]) - tudo vazio/None se as duas chamadas
    falharem ou nada for identificado (nunca inventa)."""
    tipo_documento, premissas, projecoes, riscos, _motivo_falha = _extrair_premissas_projecoes_raw(
        texto, titulo, chave, modelo, modelo_fallback, pular_principal=pular_principal,
    )
    return tipo_documento, premissas, projecoes, riscos


def _extrair_premissas_projecoes_raw(
    texto: str, titulo: str, chave: str, modelo: str, modelo_fallback: str,
    pular_principal: bool = False,
) -> tuple:
    """Implementacao real de _extrair_premissas_projecoes (ver docstring
    la' pro resto do contrato) - expoe TAMBEM `motivo_falha` (None/'cota'/
    'indisponivel'), mesmo racional de _extrair_dados_estruturados_raw
    (ver docstring la'): distingue 'nao achou nada no documento'
    (resultado legitimo) de 'falha TECNICA' (precisa retentativa) - usado
    so' por data/research/resumir.py:_gerar_pos_narrativa (correcao de
    cache 2026-12-17, ver data/ia_cache.py:chave_research_pos_narrativa).
    `conteudo is None` SO' acontece no 2o caso, mesmo sinal deterministico
    explicado la'."""
    conteudo, motivo, _ = _chamar_groq_com_fallback(
        chave, modelo, modelo_fallback,
        [
            {"role": "system", "content": _PROMPT_PREMISSAS_PROJECOES},
            {"role": "user", "content": f"Titulo: {titulo}\n\nTexto:\n{texto[:_LIMITE_TEXTO_DIRETO]}"},
        ],
        max_tokens=300,
        pular_principal=pular_principal,
    )
    if conteudo is None:
        return None, [], {}, [], motivo

    def _campo(nome: str) -> str | None:
        m = re.search(rf"{nome}:\s*([^\n]+)", conteudo, re.IGNORECASE)
        if not m:
            return None
        valor = m.group(1).strip()
        if not valor or "NAO_IDENTIFICADO" in valor.upper() or "NÃO_IDENTIFICADO" in valor.upper():
            return None
        return valor

    tipo_documento = _campo("TIPO_DOCUMENTO")
    if tipo_documento and tipo_documento.upper() not in _TIPOS_DOCUMENTO_VALIDOS:
        # modelo devolveu algo fora da lista fechada - nao confia num
        # rotulo livre, melhor None (nao-identificado) que um valor errado.
        tipo_documento = None
    elif tipo_documento:
        tipo_documento = tipo_documento.upper()

    premissas_bruto = _campo("PREMISSAS")
    premissas = [p.strip() for p in premissas_bruto.split("|") if p.strip()] if premissas_bruto else []

    riscos_bruto = _campo("RISCOS")
    riscos = [r.strip() for r in riscos_bruto.split("|") if r.strip()] if riscos_bruto else []

    projecoes = {}
    for chave_projecao, rotulo in (
        ("receita", "PROJECAO_RECEITA"),
        ("ebitda_margem", "PROJECAO_EBITDA_MARGEM"),
        ("lucro", "PROJECAO_LUCRO"),
    ):
        valor = _campo(rotulo)
        if valor:
            projecoes[chave_projecao] = valor

    return tipo_documento, premissas, projecoes, riscos, None


_PROMPT_EXTRACAO_CHUNK = (
    "Voce esta vendo so' UM PEDACO de um conteudo maior (nao o documento "
    "inteiro). Extraia em topicos curtos e objetivos todo fato, numero, "
    "nome (pessoa/empresa/indicador), data, guidance, preco-alvo, "
    "recomendacao e citacao relevante que aparecer NESTE PEDACO - sem "
    "narrativa, sem introducao, sem comentario seu, so' os pontos. Nunca "
    "invente nada que nao esteja no texto. Se este pedaco nao tiver "
    "nenhuma informacao de mercado relevante (saudacao, publicidade, "
    "repeticao, transicao), responda exatamente: SEM_CONTEUDO_RELEVANTE"
)

# instrucoes extras por tipo de conteudo, anexadas ao prompt de sistema -
# ajustam so' a PRIORIZACAO do que entra no resumo (o formato de secoes
# acima e' sempre o mesmo). Chave = resultado de _detectar_foco().
_FOCO_POR_TIPO = {
    "MORNING_CALL": (
        "\n\nEste conteudo e' a transcricao de um programa de mercado ao vivo da manha "
        "(Morning Call, Resumo da Manha, Fechamento de Mercado ou similar). NUNCA produza um "
        "resumo generico tipo 'o mercado deve acompanhar inflacao, juros e cenario externo' - "
        "isso nao diz nada que o texto realmente trouxe; se o episodio citou um numero, um "
        "nome ou um evento especifico, ESSE e' o resumo, nao uma generalizacao em torno dele.\n\n"
        "ESTRUTURA (use estes 2 blocos EXATAMENTE quando houver informacao real pra cada um - "
        "nunca crie um subitem so' pra preencher, omita o que o episodio nao cobriu):\n\n"
        "O QUE IMPORTA HOJE - texto corrido (nao bullet por subtema, a nao ser que vire "
        "confuso misturado) cobrindo so' os temas que o programa de fato mencionou, dentre: "
        "Brasil (politica/fiscal/atividade), Exterior (geopolitica, EUA, China etc.), Juros "
        "(Selic/Copom/Fed), Cambio (dolar), Commodities (petroleo/minerio/graos), Acoes "
        "(movimentos/destaques especificos de empresas). Nao force um tema sem base no "
        "conteudo - um episodio que so falou de juros e cambio tem so esses 2 pontos, nao os "
        "6.\n\n"
        "MARCADORES DE TEMPO (OBRIGATORIO quando o texto trouxer marcador proximo - nao e' "
        "opcional feito o resto da estrutura): o texto da transcricao traz marcadores "
        "'[MM:SS]' (ou '[HH:MM:SS]' pra episodios mais longos) indicando em que ponto do "
        "video cada trecho foi falado. Pra CADA tema que voce escrever em O QUE IMPORTA "
        "HOJE, procure o marcador mais proximo do trecho correspondente no texto fornecido "
        "e cite-o entre parenteses logo apos o ponto (ex: 'o episodio discutiu a reacao do "
        "petroleo a tensao no Oriente Medio (por volta de 05:30)') - isso vale pra TODOS os "
        "temas do bloco, nao so' pro primeiro ou pro que parecer mais importante; so' deixe "
        "de citar um marcador se, de fato, nao houver nenhum marcador no texto fornecido "
        "proximo daquele trecho especifico. Nunca invente um horario que nao esteja marcado "
        "no texto, e nunca copie o marcador bruto '[MM:SS]' pra dentro da sua frase - "
        "reescreva como 'por volta de MM:SS' ou equivalente em portugues natural.\n\n"
        "DESTAQUES - texto corrido curto (nao lista) citando os tickers/ativos especificos "
        "REALMENTE nomeados no episodio e o que foi dito sobre cada um (ex: '<b>PETR4</b>: "
        "Genial cita possivel revisao de guidance'), nunca 'as acoes em geral' ou 'o "
        "Ibovespa' sozinho (indices/moeda ja aparecem em O QUE IMPORTA HOJE). Quando o "
        "episodio tambem mencionar um risco ou uma perspectiva especifica pra esse mesmo "
        "ativo (ex: 'mas alerta pro risco de uma safra mais fraca'), inclua isso na mesma "
        "frase do ativo - nunca invente um risco/perspectiva que o episodio nao tenha "
        "mencionado pra aquele ativo especifico. Omita este bloco inteiro se nenhum ativo "
        "especifico foi nomeado.\n\n"
        "Se o episodio nao tiver conteudo real o bastante pra preencher nem O QUE IMPORTA "
        "HOJE com um tema especifico (ex: saudacao/intro/tecnico sem fala de mercado), use o "
        "formato narrativo generico (sem esses 2 titulos) em vez de forcar a estrutura vazia.\n\n"
        "FATO vs VISAO DA CASA/ANALISTA vs ESTIMATIVA/PROJECAO vs SUA LEITURA (reforcando a "
        "regra geral, ainda mais importante aqui por ser um programa com varias vozes): "
        "dentro de cada ponto, deixe explicito QUEM no programa disse o que (apresentador/"
        "economista/analista pelo nome). Um numero/resultado/evento divulgado e' FATO - "
        "escreva direto. Uma expectativa ou opiniao de quem esta falando ('a Genial acredita"
        "...', 'o economista espera...') e' VISAO DA CASA/ANALISTA - atribua sempre a essa "
        "pessoa/casa. Quando essa pessoa/casa der um NUMERO especifico de projecao (ex: 'a "
        "Genial projeta Selic a 11% no fim do ano', 'o economista estima inflacao de 4,2%') "
        "isso e' uma ESTIMATIVA/PROJECAO - identifique o numero E quem projetou, nunca "
        "apresente como um dado ja' confirmado. Nenhuma dessas duas (visao ou estimativa) "
        "pode aparecer como fato de mercado. Se VOCE precisar conectar pontos que o programa "
        "nao conectou explicitamente, isso e' SUA LEITURA - sinalize com 'o que sugere...' ou "
        "equivalente, nunca como se fosse dito no programa.\n\n"
        "NUNCA invente: uma tese de investimento que o programa nao defendeu; um impacto ou "
        "consequencia que o programa nao mencionou; um 'consenso de mercado' que ninguem no "
        "programa citou; preco-alvo ou recomendacao de compra/venda (a nao ser que alguem no "
        "programa tenha dito isso literalmente, com atribuicao); ou causalidade entre dois "
        "fatos que o programa nao conectou. Ignore trechos de saudacao, publicidade ou "
        "conversa sem conteudo de mercado."
    ),
    "ACOES": (
        "\n\nEste conteudo e' um relatorio de research sobre uma empresa/acao. Siga o "
        "fio empresa -> resultado -> receita/EBITDA/lucro/margem -> guidance -> "
        "valuation -> recomendacao -> riscos, so' com o que estiver no texto. Se um "
        "analista for citado pelo nome, use a cadeia nome do analista -> tese -> "
        "numeros -> conclusao. Mencione preco-alvo ou recomendacao SOMENTE se estiverem "
        "explicitos no texto."
    ),
    "MACRO": (
        "\n\nEste conteudo e' sobre um indicador ou evento macroeconomico. Siga o fio "
        "indicador/evento -> autoridade/dirigente que falou (nomeie-a) -> o que foi "
        "dito ou o resultado divulgado -> reacao dos mercados -> implicacoes e proximos "
        "dados relevantes."
    ),
}


def _normalizar_formatacao(texto: str) -> str:
    """O prompt proibe markdown (o resultado e' inserido como HTML puro via
    unsafe_allow_html, com <b> como unica tag permitida), mas na pratica o
    modelo (gpt-oss-20b, reasoning_effort=low - rapido, nao muito obediente
    a instrucao de formatacao) as vezes volta a usar **negrito** markdown
    mesmo assim. Em vez de brigar so' via prompt (nao 100% confiavel),
    normaliza aqui: converte **texto** -> <b>texto</b> e limpa qualquer
    asterisco/cerquilha solta que sobrar - garante o resultado certo
    independente do modelo obedecer ou nao."""
    texto = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", texto)
    texto = re.sub(r"[*#]", "", texto)
    return texto.strip()


def _detectar_foco(casa: str, tipo: str) -> str | None:
    """Mapeia (casa, tipo) do relatorio pra uma chave de _FOCO_POR_TIPO, ou
    None se nenhum foco especifico se aplicar (usa so' o prompt generico).
    Lives da Genial (Morning Call, Resumo da Manha, Fechamento de Mercado
    etc - ver data/research/genial_lives.py) sao todas comentario de
    mercado ao vivo, tratadas com o mesmo foco independente do subtitulo
    exato do programa."""
    if casa == "Genial (Lives)":
        return "MORNING_CALL"
    if tipo in _FOCO_POR_TIPO:
        return tipo
    return None


def _extrair_texto_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        tag.decompose()
    linhas = [l.strip() for l in soup.get_text(separator="\n").splitlines() if l.strip()]
    return "\n".join(linhas)


def _extrair_texto_pdf_pypdf(conteudo: bytes) -> str | None:
    """1a tentativa: pypdf (ja usado antes desta mudanca, mantido exatamente
    igual). None (nunca excecao) se a biblioteca estiver ausente, o PDF for
    protegido/corrompido, ou nao houver texto extraivel (PDF so' de imagem)."""
    try:
        import pypdf
    except ImportError:
        return None
    try:
        leitor = pypdf.PdfReader(BytesIO(conteudo))
        paginas = [p.extract_text() or "" for p in leitor.pages[:15]]
        texto = "\n".join(paginas).strip()
        return texto or None
    except Exception:
        return None


def _extrair_texto_pdf_pdfplumber(conteudo: bytes) -> str | None:
    """2a tentativa (so' roda se pypdf nao extraiu nada): pdfplumber usa
    um parser de layout diferente (pdfminer.six por baixo) - cobre PDFs
    com fontes/encoding/estrutura que fazem pypdf devolver string vazia
    silenciosamente mesmo com texto real embutido (achado da auditoria de
    extracao, 2026-11-12: nenhum PDF real testado neste repo precisou
    deste fallback pra ja' funcionar, mas e' um gap conhecido de pypdf
    documentado pela comunidade - fallback preventivo, nao especulativo:
    mesma categoria de arquivo que pypdf as vezes falha em ler). Mesmo
    contrato: None (nunca excecao) se a biblioteca estiver ausente ou nao
    houver texto extraivel."""
    try:
        import pdfplumber
    except ImportError:
        return None
    try:
        with pdfplumber.open(BytesIO(conteudo)) as pdf:
            paginas = [(pagina.extract_text() or "") for pagina in pdf.pages[:15]]
        texto = "\n".join(paginas).strip()
        return texto or None
    except Exception:
        return None


_ocr_disponivel_cache: bool | None = None  # cache de 1 checagem por processo


def _ocr_disponivel() -> bool:
    """True SO' se pytesseract + pdf2image estiverem instalados E o
    binario real do Tesseract responder - checagem ATIVA (nunca so' "o
    import funcionou"): pytesseract importa sem erro mesmo sem o binario
    do Tesseract instalado no sistema, so' falha na HORA de chamar. Nunca
    finge que OCR esta disponivel quando na verdade nao esta.

    LIMITACAO HONESTA (validada 2026-11-12, nao um "TODO" escondido): o
    ambiente de desenvolvimento/CI deste repositorio NAO TEM Tesseract
    instalado (nem pytesseract/pdf2image no requirements.txt) - esta
    funcao retorna False aqui, e _extrair_texto_pdf_ocr abaixo so' e'
    exercitado por teste com mock, nunca com OCR real rodando. Pra
    habilitar de verdade: instalar o binario Tesseract no sistema (ex:
    apt.txt com tesseract-ocr + poppler-utils no Streamlit Community
    Cloud) e adicionar pytesseract+pdf2image ao requirements.txt - nenhum
    dos dois foi feito aqui (dependencia de infra do servidor, fora do
    escopo desta mudanca e nao validavel sem acesso a esse ambiente)."""
    global _ocr_disponivel_cache
    if _ocr_disponivel_cache is not None:
        return _ocr_disponivel_cache
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        import pdf2image  # noqa: F401 - so' confirma que o pacote existe
        _ocr_disponivel_cache = True
    except Exception:
        _ocr_disponivel_cache = False
    return _ocr_disponivel_cache


def _extrair_texto_pdf_ocr(conteudo: bytes) -> str | None:
    """Ultimo recurso, so' pra PDF de imagem escaneada (pypdf E pdfplumber
    nao acharam nenhum texto real) - rasteriza cada pagina (pdf2image,
    precisa do binario poppler) e roda OCR (pytesseract, precisa do
    binario Tesseract). So' tenta se _ocr_disponivel() confirmar os
    binarios reais presentes - nunca lanca excecao pra quem chama (mesmo
    padrao dos dois extratores acima). Ver limitacao em _ocr_disponivel:
    nao exercitado com OCR real neste ambiente, so' com mock em teste."""
    if not _ocr_disponivel():
        return None
    try:
        import pytesseract
        from pdf2image import convert_from_bytes
        imagens = convert_from_bytes(conteudo, dpi=200)[:15]
        textos = [pytesseract.image_to_string(imagem, lang="por+eng") for imagem in imagens]
        texto = "\n".join(textos).strip()
        return texto or None
    except Exception:
        return None


def _extrair_texto_pdf(conteudo: bytes) -> tuple:
    """(texto, motivo_se_falhou) - tenta pypdf -> pdfplumber -> OCR, nessa
    ordem (do mais rapido/confiavel pro mais custoso), cada um so' roda se
    o anterior nao extraiu nada. `motivo` distingue "tentou tudo e nao
    achou texto, OCR indisponivel neste ambiente" de "tentou tudo
    (incluindo OCR real) e nao achou texto mesmo assim" - pra log/UI nunca
    confundir os dois casos."""
    texto = _extrair_texto_pdf_pypdf(conteudo)
    if texto:
        return texto, None
    texto = _extrair_texto_pdf_pdfplumber(conteudo)
    if texto:
        return texto, None
    if not _ocr_disponivel():
        return None, (
            "PDF sem texto extraivel por pypdf/pdfplumber (provavelmente escaneado) - "
            "OCR indisponivel neste ambiente (Tesseract/pytesseract/pdf2image nao instalados)"
        )
    texto = _extrair_texto_pdf_ocr(conteudo)
    if texto:
        return texto, None
    return None, "PDF sem texto extraivel mesmo com OCR (imagem ilegivel, pagina vazia ou PDF protegido)"


def obter_texto_relatorio(link: str) -> tuple:
    """Baixa e extrai o texto de um relatorio (HTML ou PDF). Retorna
    (texto, motivo_falha) - texto=None se nao der pra extrair (exige
    login, PDF protegido/escaneado, pypdf ausente etc), com o motivo.

    Usa curl_cffi (impersonate="chrome") em vez de `requests` puro: as
    paginas de relatorio (testado com a Genial) ficam atras do mesmo WAF
    por fingerprint de TLS que a home - com `requests` normal a conexao
    simplesmente nao responde (timeout), curl_cffi contorna reproduzindo
    o handshake TLS de um Chrome de verdade."""
    if not permitido(link):
        return None, "bloqueado pelo robots.txt"
    try:
        r = cffi_requests.get(link, headers=HEADERS, impersonate="chrome", timeout=TIMEOUT)
        r.raise_for_status()
    except Exception as e:
        return None, f"erro ao baixar: {e}"

    ctype = r.headers.get("Content-Type", "")
    if "pdf" in ctype or link.lower().endswith(".pdf"):
        texto, motivo_pdf = _extrair_texto_pdf(r.content)
        if texto is None:
            return None, motivo_pdf
        if len(texto) < _TAMANHO_MIN_TEXTO:
            # mesma checagem do caminho HTML abaixo (ver _TAMANHO_MIN_TEXTO) -
            # sem isso, um PDF so' com capa/pagina de rosto (texto curto,
            # tecnicamente "extraivel") seguia pro Groq como se fosse um
            # relatorio completo.
            return None, "conteudo muito curto (PDF so' com capa/pagina de rosto, sem conteudo analitico extraivel)"
        return texto, None

    texto = _extrair_texto_html(r.text)
    if len(texto) < _TAMANHO_MIN_TEXTO:
        return None, "conteudo muito curto (provavelmente exige login)"
    return texto, None


def _chamar_groq(chave: str, modelo: str, mensagens: list, max_tokens: int) -> tuple:
    """POST generico pro endpoint de chat completions da Groq. Retorna
    (conteudo, motivo_falha) - motivo_falha='cota' especificamente em erro
    429 (rate limit/cota esgotada), pra UI mostrar um aviso diferenciado.
    Usado tanto pelo resumo narrativo final quanto pela extracao por
    pedaco de texto longo (ver _condensar_texto_longo)."""
    try:
        r = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {chave}", "Content-Type": "application/json"},
            json={
                "model": modelo,
                "messages": mensagens,
                "temperature": 0.2,
                "max_tokens": max_tokens,
                "reasoning_effort": config.GROQ_REASONING_EFFORT,
            },
            timeout=30,
        )
        if r.status_code == 429:
            return None, "cota"
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip(), None
    except Exception as e:
        return None, str(e)


def _log_erro_ia(modelo: str, tipo_erro: str, detalhe: str):
    """Diagnostico tecnico (resiliencia do Research, 2026-10-01) - NUNCA
    mostrado ao usuario (ver _chamar_groq_com_fallback, que so' repassa
    pra UI um motivo de um conjunto pequeno e seguro: None/'cota'/
    'indisponivel'). print() de proposito, nao logging - mesmo padrao ja
    usado em data/research/__init__.py:coletar_casa: Streamlit Cloud
    captura stdout no painel de Logs, da' pra depurar sem expor nada pro
    usuario final. provedor e' sempre Groq neste modulo (unico provedor
    de IA do research hoje)."""
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[research-ia] {agora} provedor=Groq modelo={modelo} tipo_erro={tipo_erro} detalhe={detalhe}")


def _log_gate_premissas(link: str, titulo: str, item_id: str, status: str, motivo: str):
    """Log estruturado (mesmo padrao/motivo de _log_erro_ia: print() de
    proposito, Streamlit Cloud captura stdout no painel de Logs) de UMA
    premissa/projecao/risco REJEITADA (NAO_SUSTENTADA/CONTRADITORIA) pelo
    gate de verificar_e_filtrar_premissas - mecanismo de rastreabilidade
    escolhido de proposito pra NAO exigir coluna/tabela nova no banco
    (research_premissas nao ganha nenhuma migracao so' pra guardar o
    motivo de rejeicao de um item que, por definicao, nunca chega a ser
    persistido). Preserva link/titulo (referencia a fonte) em toda
    decisao, mesmo a que descarta - auditoria futura consegue achar QUAL
    publicacao gerou aquele item rejeitado."""
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(
        f"[research-ia-gate-premissas] {agora} status={status} item={item_id} "
        f"link={link!r} titulo={titulo!r} motivo={motivo!r}"
    )


def _chamar_groq_com_fallback(
    chave: str, modelo_principal: str, modelo_fallback: str, mensagens: list, max_tokens: int,
    pular_principal: bool = False,
) -> tuple:
    """Resiliencia do pipeline de resumo (2026-10-01): tenta modelo_principal;
    se falhar (cota/rate-limit OU qualquer erro tecnico - timeout, 5xx,
    conexao - nunca por falta de conteudo, que nem chega aqui), tenta
    modelo_fallback UMA unica vez - nunca repete indefinidamente nem fica
    martelando uma fonte ja' sabida esgotada. Mesma chave/conta Groq, SEM
    credencial nova (ver config.GROQ_MODELO_FALLBACK).

    Retorna (conteudo, motivo_seguro, usou_fallback). motivo_seguro e'
    SEMPRE None, 'cota' ou 'indisponivel' - NUNCA o texto cru da excecao
    (HTTP status, stack trace, nome de excecao) - isso so' vai pro log
    tecnico via _log_erro_ia, nunca pra UI (ver ui/research_tab.py).

    pular_principal=True pula direto pro fallback sem tentar o principal
    de novo - usado quando o principal ja' confirmou falha NESTA MESMA
    geracao de resumo (ver _condensar_texto_longo, que processa varios
    pedacos em sequencia e nao vale a pena retentar um modelo que acabou
    de falhar ha' poucos segundos, especialmente cota - a janela de rate
    limit nao reseta nesse intervalo)."""
    if not pular_principal:
        conteudo, motivo = _chamar_groq(chave, modelo_principal, mensagens, max_tokens)
        if conteudo is not None:
            return conteudo, None, False
        _log_erro_ia(modelo_principal, "cota" if motivo == "cota" else "erro_tecnico", motivo)

    conteudo, motivo = _chamar_groq(chave, modelo_fallback, mensagens, max_tokens)
    if conteudo is not None:
        return conteudo, None, True
    _log_erro_ia(modelo_fallback, "cota" if motivo == "cota" else "erro_tecnico", motivo)
    return None, ("cota" if motivo == "cota" else "indisponivel"), True


def _condensar_texto_longo(texto: str, chave: str, modelo: str, modelo_fallback: str) -> tuple:
    """Documento acima de _LIMITE_TEXTO_DIRETO: divide em pedacos de
    _TAMANHO_CHUNK chars, extrai so' os fatos/numeros/nomes de CADA pedaco
    (chamada leve, _PROMPT_EXTRACAO_CHUNK) e junta os extratos num texto
    condensado - isso vira o 'texto' que alimenta o resumo narrativo de
    verdade (resumir_com_groq), preservando informacao que estaria depois
    do corte de um truncamento cru. Retorna (texto_condensado, motivo,
    pular_principal) - texto_condensado=None se QUALQUER pedaco falhar de
    verdade mesmo com fallback - melhor avisar que o resumo nao pode ser
    gerado do que resumir so' metade do conteudo sem avisar.
    pular_principal=True quando o modelo principal falhou em algum pedaco
    (cota ou erro tecnico) - repassado pra resumir_com_groq pular direto
    pro fallback na chamada narrativa final tambem, em vez de tentar de
    novo um modelo que acabou de falhar poucos segundos atras."""
    pedacos = [texto[i:i + _TAMANHO_CHUNK] for i in range(0, len(texto), _TAMANHO_CHUNK)]
    extratos = []
    pular_principal = False
    for pedaco in pedacos:
        conteudo, motivo, usou_fallback = _chamar_groq_com_fallback(
            chave, modelo, modelo_fallback,
            [
                {"role": "system", "content": _PROMPT_EXTRACAO_CHUNK},
                {"role": "user", "content": pedaco},
            ],
            max_tokens=800,
            pular_principal=pular_principal,
        )
        pular_principal = pular_principal or usou_fallback
        if conteudo is None:
            return None, motivo, pular_principal
        if "SEM_CONTEUDO_RELEVANTE" not in conteudo:
            extratos.append(conteudo.strip())
    if not extratos:
        return None, "conteúdo sem informação de mercado relevante (após leitura por partes)", pular_principal
    return "\n\n".join(extratos), None, pular_principal


def resumir_com_groq(texto: str, titulo: str, casa: str = "", tipo: str = "") -> tuple:
    """Resume via Groq (free tier), com fallback automatico de modelo
    (2026-10-01, resiliencia - ver _chamar_groq_com_fallback) se o
    principal esgotar cota/rate-limit ou falhar por erro tecnico: mesma
    conta/chave Groq, so' um segundo modelo id
    (config.GROQ_MODELO_FALLBACK) - sem credencial nova. So' retorna
    resumo=None (e' quando a UI mostra "Resumo indisponível") se os DOIS
    modelos falharem. Retorna (resumo, motivo_falha, dados_estruturados).
    motivo_falha e' sempre None, 'cota', 'indisponivel' ou
    'sem_credencial' (GROQ_API_KEY ausente/vazia em st.secrets ou no
    ambiente - caso DIFERENTE de 'indisponivel', que e' temporario) -
    nunca o texto cru de uma excecao (isso so' vai pro log tecnico,
    nunca pra UI).
    dados_estruturados = {"preco_alvo": float|None, "recomendacao": str|None}
    - sempre {} (nunca None) quando resumo != None, pra quem chama poder
    fazer dados_estruturados.get(...) sem checar None antes.

    casa/tipo (opcionais, vem do item de research - ver CASAS em
    data/research/__init__.py) so' ajustam a PRIORIZACAO do prompt via
    _detectar_foco/_FOCO_POR_TIPO - nunca mudam o formato de secoes nem
    liberam o modelo a inventar informacao.

    Texto acima de _LIMITE_TEXTO_DIRETO passa primeiro por
    _condensar_texto_longo (resumo por partes) em vez de ser truncado cru -
    uma transcricao de Morning Call de 30min (~36 mil chars) nao cabia
    inteira antes; agora o conteudo depois do caractere 12000 nao e' mais
    simplesmente descartado."""
    chave, modelo = config.obter_credenciais_groq()
    modelo_fallback = config.obter_modelo_groq_fallback()
    if not chave:
        # bug real (investigacao 2026-10-19, confirmado por leitura de
        # codigo): esta funcao documenta (docstring acima) que
        # motivo_falha e' SEMPRE None, "cota" ou "indisponivel" - nunca
        # texto cru de excecao, "isso so' vai pro log tecnico, nunca pra
        # UI". Este branch especifico quebrava essa promessa, devolvendo
        # a string tecnica direto - ui/research_tab.py so' reconhece
        # "cota"/"indisponivel" (os 2 avisos st.warning claros), entao
        # "GROQ_API_KEY não configurada em st.secrets" caia no ramo
        # generico (st.caption(f"Resumo indisponível ({motivo}).")) e
        # aparecia literalmente pro usuario final - nao expõe o VALOR da
        # chave (nunca havia segredo real vazando), mas e' justamente o
        # tipo de mensagem tecnica que a funcao promete nunca mostrar.
        # Credencial ausente e' um caso DIFERENTE de "indisponivel"
        # (temporario) - tem aviso proprio (_AVISO_SEM_CREDENCIAL).
        return None, "sem_credencial", {}

    pular_principal = False
    if len(texto) > _LIMITE_TEXTO_DIRETO:
        texto, motivo, pular_principal = _condensar_texto_longo(texto, chave, modelo, modelo_fallback)
        if texto is None:
            return None, motivo, {}

    foco = _detectar_foco(casa, tipo)
    prompt_sistema = _PROMPT_SISTEMA + _FOCO_POR_TIPO.get(foco, "")

    conteudo, motivo, usou_fallback = _chamar_groq_com_fallback(
        chave, modelo, modelo_fallback,
        [
            {"role": "system", "content": prompt_sistema},
            {"role": "user", "content": f"Titulo: {titulo}\n\nTexto do relatorio:\n{texto}"},
        ],
        max_tokens=config.GROQ_MAX_TOKENS,
        pular_principal=pular_principal,
    )
    if conteudo is None:
        return None, motivo, {}

    # qual dos 2 modelos de fato gerou ESTE resumo (usou_fallback vem da
    # chamada narrativa final acima, a que produz 'conteudo') - usado so'
    # como metadado de auditoria/debug na coluna "modelo" do cache global
    # (data/ia_cache.py:resumos_ia_cache); achado real (FASE 8, 2026-10-08):
    # essa informacao ja' era calculada aqui mas descartada (`_`) antes
    # dessa correcao, entao a coluna ficava sempre vazia.
    modelo_usado = modelo_fallback if usou_fallback else modelo
    dados_estruturados = {"modelo": modelo_usado}
    if tipo in _TIPOS_COM_DADOS_ESTRUTURADOS:
        # mesma chamada/texto ja' carregado - so' mais uma requisicao HTTP
        # leve (max_tokens=60) pra Groq, nenhum novo download de pagina.
        # Falha aqui nunca derruba o resumo narrativo (ja pronto acima) -
        # so' os campos extra ficam None.
        # pular_principal=usou_fallback (vem da chamada narrativa acima):
        # se o principal ja' falhou NESTA MESMA geracao, nao vale retentar
        # um modelo que acabou de falhar ha' poucos segundos (mesmo
        # racional de _condensar_texto_longo) - mas mesmo quando o
        # principal respondeu de primeira pro resumo narrativo, estas 2
        # chamadas seguintes ainda tem fallback proprio (ver
        # _extrair_dados_estruturados/_extrair_premissas_projecoes): o
        # TPM (limite por minuto) e' por MODELO, a 2a/3a chamada da mesma
        # geracao pode esgotar o principal mesmo quando a 1a nao esgotou.
        preco_alvo, recomendacao, motivo_dados = _extrair_dados_estruturados_raw(
            texto, titulo, chave, modelo, modelo_fallback, pular_principal=usou_fallback,
        )
        dados_estruturados["preco_alvo"] = preco_alvo
        dados_estruturados["recomendacao"] = recomendacao
        # biblioteca permanente (ver _gerar_resumo/store.salvar_premissas) -
        # mesmo texto/escopo da chamada acima, so' mais uma chamada leve.
        tipo_documento, premissas, projecoes, riscos, motivo_premissas = _extrair_premissas_projecoes_raw(
            texto, titulo, chave, modelo, modelo_fallback, pular_principal=usou_fallback,
        )
        dados_estruturados["tipo_documento"] = tipo_documento
        dados_estruturados["premissas"] = premissas
        dados_estruturados["projecoes"] = projecoes
        dados_estruturados["riscos"] = riscos
        # Estagio POS-NARRATIVO (correcao de cache 2026-12-17, ver
        # data/ia_cache.py:chave_research_pos_narrativa e
        # _gerar_resumo/_gerar_pos_narrativa abaixo): sinaliza se ALGUMA
        # destas 2 chamadas falhou por motivo TECNICO (cota/
        # indisponibilidade) - nunca por "nada identificado no
        # documento", que e' um resultado LEGITIMO e nunca deve forcar
        # retentativa. So' usado por _gerar_resumo pra decidir se o
        # estagio pos-narrativo desta geracao pode ser cacheado como
        # definitivo ou precisa ficar pendente pra uma retentativa futura.
        dados_estruturados["pos_narrativa_falhou_tecnicamente"] = bool(motivo_dados or motivo_premissas)

    return _normalizar_formatacao(conteudo), None, dados_estruturados


# Texto literal duplicado de proposito (mesmo padrao ja' usado neste
# repositorio pra sinais de erro, ver data/research/store.py:
# _SINAIS_TABELA_AUSENTE pro racional de duplicar em vez de importar entre
# modulos) - e' o MESMO texto gravado em verificar_e_filtrar_premissas
# abaixo (motivo de rejeicao quando o gate M3 bate em cota nos 2 modelos)
# e ja' usado por store.py:_MARCADOR_GATE_INDISPONIVEL_POR_COTA pra
# reconhecer essa mesma condicao do lado da leitura.
_MARCADOR_GATE_INDISPONIVEL_POR_COTA = "verificacao por ia indisponivel"


def _gate_falhou_por_cota(gate_detalhe: dict) -> bool:
    """True SO' se o gate de verificar_e_filtrar_premissas rodou (havia
    pelo menos 1 item pra verificar) e TODOS os itens foram rejeitados
    pelo motivo exato de falha TECNICA (cota/indisponibilidade dos 2
    modelos), nunca por rejeicao de conteudo real (citacao fabricada,
    numero/indicador errado) - mesma logica de
    store.py:_linha_vazia_por_cota, duplicada de proposito aqui (nao
    importada - resumir.py nao depende de store.py pra decisao de
    controle, so' pra persistencia).

    Usado so' por _gerar_resumo/_gerar_pos_narrativa (correcao de cache
    2026-12-17, ver data/ia_cache.py:chave_research_pos_narrativa) pra
    decidir se o ESTAGIO POS-NARRATIVO desta geracao pode ser cacheado
    como definitivo (gate rejeitou de verdade, ou nem rodou) ou precisa
    ficar pendente pra uma retentativa futura reprocessar so' o gate.
    False (nunca bloqueia retentativa por engano) em qualquer ambiguidade:
    gate nao rodou (sem itens), ou PELO MENOS UM item foi classificado por
    um motivo que nao e' cota."""
    entradas = list(gate_detalhe.get("premissas") or [])
    entradas.extend((gate_detalhe.get("projecoes") or {}).values())
    entradas.extend(gate_detalhe.get("riscos") or [])
    if not entradas:
        return False
    return all(
        isinstance(e, dict) and _MARCADOR_GATE_INDISPONIVEL_POR_COTA in (e.get("motivo") or "").lower()
        for e in entradas
    )


def _gerar_resumo(
    link: str, titulo: str, extrator_texto, casa: str, tipo: str,
    tickers: list = None, data_publicacao: str = None,
) -> dict:
    """Fluxo de geracao de verdade (extrai texto -> Groq -> grava em
    research_itens) - EXATAMENTE o que obter_resumo fazia antes do cache
    global existir (ver obter_resumo). Chamado por
    ia_cache.obter_resumo_com_cache so' em cache miss.

    Gate de fidelidade (Fase 4, 2026-10-23, ver data/research/qualidade.py):
    roda AQUI, nunca depois - e' a UNICA janela em que `texto` (original)
    ainda existe em memoria (store.py nunca persiste o texto completo).
    Resumo reprovado (numero/ticker/causalidade sem base no original)
    NUNCA e' cacheado nem persistido - motivo_indisponivel generico
    ('indisponivel', mesmo bucket seguro que falha tecnica) pra UI; o
    motivo DETALHADO (pode conter trecho citado do resumo) so' vai pro
    log tecnico via _log_erro_ia, nunca pro usuario final."""
    extrator = extrator_texto or obter_texto_relatorio
    texto, motivo = extrator(link)
    if texto is None:
        return {"resumo": None, "motivo_indisponivel": motivo, "preco_alvo": None, "recomendacao": None}

    resumo, motivo, dados_estruturados = resumir_com_groq(texto, titulo, casa=casa, tipo=tipo)
    if resumo is None:
        return {"resumo": None, "motivo_indisponivel": motivo, "preco_alvo": None, "recomendacao": None}

    motivo_gate = qualidade.validar_fidelidade(resumo, texto, titulo)
    if motivo_gate is not None:
        _log_erro_ia(dados_estruturados.get("modelo"), "gate_qualidade", motivo_gate)
        return {"resumo": None, "motivo_indisponivel": "indisponivel", "preco_alvo": None, "recomendacao": None}

    preco_alvo = dados_estruturados.get("preco_alvo")
    recomendacao = dados_estruturados.get("recomendacao")
    # modelo real que gerou o resumo (pode ser o fallback - ver
    # resumir_com_groq), nunca presumido - achado real corrigido, FASE 8
    # (antes sempre assumia o modelo PRINCIPAL, mesmo quando o fallback
    # de fato respondeu). None (nunca um modelo chutado) no caso
    # defensivo em que dados_estruturados nao trouxer a chave.
    modelo_usado = dados_estruturados.get("modelo")
    store.salvar_resumo(link, resumo, modelo_usado, preco_alvo=preco_alvo, recomendacao=recomendacao)

    # Biblioteca PERMANENTE (Equity Research Library, 2026-10-30) - so'
    # grava quando a extracao achou PELO MENOS um campo real (nunca uma
    # linha vazia so' pra marcar "foi analisado"). So' roda pra tipo
    # ACOES (ver _TIPOS_COM_DADOS_ESTRUTURADOS/resumir_com_groq) - as
    # chaves abaixo so' existem em dados_estruturados nesse caso -
    # OU pra tipo LIVE (missao noturna 2026-11-12/13, frente LIVES
    # GENIAL): uma live NUNCA passa pelo caminho ACOES (generial_lives.py
    # sempre registra "tickers": [] no metadado - nao ha' estrutura pra
    # categorizar isso na coleta), entao sem este OR explicito as
    # empresas/ativos mencionados numa live (pedido explicito: "Empresas/
    # ativos mencionados" no relatorio da live) NUNCA eram identificados
    # nem persistidos, mesmo quando a transcricao citava tickers reais -
    # a mesma uniao metadado+corpo abaixo (classificacao.py) resolve isso
    # sem exigir nenhuma estrutura ACOES-especifica que uma live nao tem.
    tipo_documento = dados_estruturados.get("tipo_documento")
    premissas = dados_estruturados.get("premissas") or []
    projecoes = dados_estruturados.get("projecoes") or {}
    riscos = dados_estruturados.get("riscos") or []
    tem_estrutura_acoes = bool(tipo_documento or premissas or projecoes or riscos or preco_alvo or recomendacao)

    # Gate de fidelidade de PREMISSAS/PROJECOES/RISCOS (Fase 3, modulo M3,
    # 2026-12-14) - mesmo racional do gate do resumo narrativo acima
    # (`texto` original so' existe em memoria NESTA janela, store.py nunca
    # persiste o texto completo): confirma CADA premissa/projecao/risco
    # contra o texto-fonte ANTES de store.salvar_premissas gravar (ver
    # verificar_e_filtrar_premissas/data/research/qualidade_premissas.py).
    # Achado real desta missao, confirmado por leitura de codigo: antes
    # desta correcao, estes 3 campos eram gravados direto, sem NENHUMA
    # checagem propria - diferente do resumo (ja protegido ha' muito
    # tempo por qualidade.validar_fidelidade acima). NAO_SUSTENTADA/
    # CONTRADITORIA nunca chegam a ser persistidas (motivo rastreavel via
    # _log_gate_premissas); PARCIALMENTE_SUSTENTADA e' persistida mas
    # marcada (gate_detalhe) como pendente de revisao humana - nenhum
    # consumidor automatico (ver data/coordenador_central/
    # premissas_operacional.py) trata isso como premissa confirmada.
    # tipo_documento/preco_alvo/recomendacao NAO passam por este gate -
    # fora do escopo desta missao (preco_alvo/recomendacao ja tem seu
    # proprio prompt restrito a "so conta se EXPLICITO no texto", ver
    # _PROMPT_DADOS_ESTRUTURADOS, extraido por uma chamada separada).
    gate_detalhe = {"premissas": [], "projecoes": {}, "riscos": []}
    gate_executou = bool(premissas or projecoes or riscos)
    # Estagio POS-NARRATIVO (correcao de cache 2026-12-17, ver
    # data/ia_cache.py:chave_research_pos_narrativa/obter_resumo abaixo) -
    # acumula se ALGUMA chamada do estagio pos-narrativo (dados
    # estruturados, extracao de premissas, gate de verificacao) bateu em
    # falha TECNICA nesta geracao; comeca com o sinal ja' vindo de
    # resumir_com_groq (dados estruturados/premissas) e, se o gate rodar,
    # soma o sinal dele tambem.
    pos_narrativa_falhou = bool(dados_estruturados.get("pos_narrativa_falhou_tecnicamente"))
    if gate_executou:
        chave_groq, modelo_principal_cfg = config.obter_credenciais_groq()
        modelo_fallback_cfg = config.obter_modelo_groq_fallback()
        premissas, projecoes, riscos, gate_detalhe = verificar_e_filtrar_premissas(
            texto, titulo, link, premissas, projecoes, riscos,
            chave_groq, modelo_principal_cfg, modelo_fallback_cfg,
            # mesmo racional de pular_principal em _extrair_dados_estruturados/
            # _extrair_premissas_projecoes acima: se o modelo que de fato
            # gerou o resumo/extracoes anteriores NESTA MESMA geracao ja'
            # foi o fallback, o principal ja' confirmou falha - nao vale
            # retentar ele de novo so' pra esta 4a chamada.
            pular_principal=(modelo_usado == modelo_fallback_cfg),
        )
        # Recalcula apos o gate: premissas/projecoes/riscos podem ter
        # zerado (tudo rejeitado) - tipo_documento/preco_alvo/recomendacao
        # (fora do gate) ainda podem sustentar a persistencia da linha.
        tem_estrutura_acoes = bool(tipo_documento or premissas or projecoes or riscos or preco_alvo or recomendacao)
        pos_narrativa_falhou = pos_narrativa_falhou or _gate_falhou_por_cota(gate_detalhe)

    if tem_estrutura_acoes or tipo == "LIVE":
        # Mencoes cruzadas (Agente C, 2026-11-12, item 2 do pedido de
        # processamento): `tickers` aqui e' SO' o metadado da fonte (o que
        # o coletor da casa categorizou) - uniao com o que o CORPO do
        # texto de fato menciona (ver data/research/classificacao.py),
        # enquanto `texto` ainda existe em memoria (unica janela possivel,
        # ver docstring desta funcao). Sem isso, um relatorio categorizado
        # so' sob um ticker mas que comenta outro de passagem nunca seria
        # achado filtrando pelo segundo - nunca o contrario (nunca REMOVE
        # um ticker do metadado por nao aparecer no texto).
        tickers_todos = classificacao.classificar_documento(tickers, texto)["tickers_todos"]
        if tem_estrutura_acoes or tickers_todos:
            # LIVE sem NENHUM ticker identificado (nem no metadado nem no
            # corpo) nunca grava uma linha vazia - mesmo principio "nunca
            # grava so' pra marcar 'foi analisado'" do caso ACOES acima.
            #
            # gate_detalhe embutido dentro da propria coluna jsonb
            # 'projecoes' (sob a chave reservada '_gate') de proposito -
            # decisao desta missao (ver pedido do Rodrigo: "se precisar de
            # coluna nova... PARE e me diga antes"): nenhuma coluna/tabela
            # nova e' necessaria porque 'projecoes' ja' e' jsonb (schema-
            # flexivel) - consumidores existentes que leem projecoes.get(
            # "receita"/"ebitda_margem"/"lucro") continuam funcionando
            # exatamente igual (essas chaves so' aparecem quando o gate
            # confirmou VERIFICADA/PARCIALMENTE_SUSTENTADA); '_gate' e' so'
            # mais uma chave, ignorada por quem nao sabe dela. Mesmo
            # principio pra 'premissas'/'riscos' (text[]): continuam listas
            # simples de string, so' que agora filtradas pelo gate - o
            # detalhe por item (status/motivo/citacao) de QUALQUER campo
            # (inclusive premissas/riscos) fica dentro de
            # projecoes['_gate'] (nunca precisou dos 2 campos virarem
            # jsonb tambem).
            projecoes_para_salvar = dict(projecoes)
            if gate_executou:
                # So' embute '_gate' quando o gate de fato rodou (havia
                # pelo menos 1 premissa/projecao/risco pra verificar) -
                # uma LIVE sem nenhum sinal estrutural (so' tickers
                # mencionados no corpo) continua gravando 'projecoes' == {}
                # exatamente como antes desta missao, nunca ganha uma
                # chave '_gate' trivialmente vazia so' por existir.
                projecoes_para_salvar["_gate"] = gate_detalhe
            store.salvar_premissas(
                link, casa=casa, titulo=titulo, tickers=tickers_todos,
                data_publicacao=data_publicacao, tipo_documento=tipo_documento,
                premissas=premissas, projecoes=projecoes_para_salvar, riscos=riscos,
                recomendacao=recomendacao, preco_alvo=preco_alvo, modelo=modelo_usado,
            )

    return {
        "resumo": resumo, "motivo_indisponivel": None, "preco_alvo": preco_alvo,
        "recomendacao": recomendacao, "modelo": modelo_usado,
        # Estagio POS-NARRATIVO (correcao de cache 2026-12-17, ver
        # data/ia_cache.py:chave_research_pos_narrativa/obter_resumo) -
        # True quando NENHUMA chamada do estagio pos-narrativo (dados
        # estruturados, extracao de premissas, gate de verificacao) bateu
        # em falha TECNICA nesta geracao - inclusive quando tipo nao e'
        # ACOES (nada a falhar). False so' quando alguma delas falhou por
        # cota/indisponibilidade - usado por obter_resumo pra decidir se
        # o 2o cache (estagio pos-narrativo) pode reaproveitar direto
        # este resultado ou precisa reprocessar numa proxima chamada.
        "pos_narrativa_ok": not pos_narrativa_falhou,
    }


def _gerar_pos_narrativa(
    link: str, titulo: str, extrator_texto, casa: str, tipo: str,
    tickers: list, data_publicacao: str, resumo_cacheado: str, modelo_cacheado: str,
) -> dict:
    """Reexecuta SO' o estagio POS-NARRATIVO (dados estruturados preco-alvo/
    recomendacao + extracao de premissas/projecoes/riscos + gate de
    verificacao de citacoes) de um link cujo RESUMO NARRATIVO ja' esta'
    cacheado com sucesso (ver obter_resumo/data/ia_cache.py:
    chave_research_pos_narrativa) - NUNCA re-chama a IA pro resumo em si:
    `resumo_cacheado`/`modelo_cacheado` vem do cache da etapa 1 (ou de uma
    geracao fresca na MESMA chamada a obter_resumo), nunca recalculados
    aqui.

    Existe pra fechar o gap confirmado na investigacao de 2026-12-16/17:
    antes desta correcao, as 4 chamadas Groq de UMA geracao (resumo
    narrativo, dados estruturados, premissas, gate) eram cacheadas como
    uma SO' unidade (data/ia_cache.py:obter_resumo_com_cache, que so'
    olha o campo de topo 'resumo') - se o resumo narrativo tinha sucesso
    mas QUALQUER chamada POSTERIOR batia em cota, a linha inteira virava
    'concluido' e _gerar_resumo nunca era chamado de novo: preco-alvo/
    recomendacao e premissas/projecoes/riscos ficavam vazios PRA SEMPRE,
    mesmo que research_premissas (ver store.py:_linha_vazia_por_cota, PR
    #459) ja' marcasse o link como pendente - aquela correcao nunca tinha
    chance de rodar porque nada re-invocava _gerar_resumo.

    Precisa extrair (e, se o documento for longo, condensar) o texto do
    relatorio DE NOVO - nunca persistido em lugar nenhum (nem
    research_itens nem o cache global, ver store.py) - mas esse custo so'
    e' pago no caminho de RETENTATIVA: na 1a geracao de um link (cache da
    etapa 1 em MISS), _gerar_resumo ja' executa as 4 chamadas de ponta a
    ponta no MESMO fluxo de sempre e obter_resumo reaproveita esse
    resultado direto (ver _gerar_narrativa/_gerar_pos_fn la'), sem chamar
    esta funcao de verdade - ZERO chamada Groq extra no caminho feliz.

    `pular_principal` (decide se tenta o modelo PRINCIPAL antes do
    fallback) e' estimado por 2 sinais, mesmo racional ja' usado pro gate
    dentro de _gerar_resumo: (1) a propria condensacao desta retentativa
    ja' confirmando falha do principal, OU (2) o modelo que gerou o
    resumo cacheado ja' ser o fallback (sinal indireto de que o principal
    ja' tinha falhado na geracao original) - nunca inventa um mecanismo
    novo.

    Retorna {"resumo": bool|None, "preco_alvo", "recomendacao"} -
    'resumo' aqui e' so' um SENTINELA de sucesso pra
    data/ia_cache.py:obter_resumo_com_cache (que so' olha esse campo de
    topo pra decidir se persiste como 'concluido' ou libera a reserva
    pra uma proxima tentativa) - NUNCA o texto do resumo em si (ja'
    cacheado na entrada da etapa 1, nao precisa duplicar). None/falso
    quando a extracao de texto falhar, a credencial estiver ausente, OU
    qualquer chamada Groq falhar tecnicamente (cota/indisponibilidade) -
    nunca cacheado como concluido, uma proxima chamada tenta de novo.
    True mesmo quando nada foi identificado de verdade no documento
    (NAO_IDENTIFICADO em tudo e' um resultado LEGITIMO, nunca mais
    reprocessado a toa)."""
    extrator = extrator_texto or obter_texto_relatorio
    texto, motivo = extrator(link)
    if texto is None:
        return {"resumo": None, "motivo_indisponivel": motivo, "preco_alvo": None, "recomendacao": None}

    chave, modelo = config.obter_credenciais_groq()
    if not chave:
        return {"resumo": None, "motivo_indisponivel": "sem_credencial", "preco_alvo": None, "recomendacao": None}
    modelo_fallback = config.obter_modelo_groq_fallback()

    pular_principal = False
    if len(texto) > _LIMITE_TEXTO_DIRETO:
        texto, motivo, pular_principal = _condensar_texto_longo(texto, chave, modelo, modelo_fallback)
        if texto is None:
            return {"resumo": None, "motivo_indisponivel": motivo, "preco_alvo": None, "recomendacao": None}
    pular_principal = pular_principal or (modelo_cacheado == modelo_fallback)

    preco_alvo, recomendacao, motivo_dados = _extrair_dados_estruturados_raw(
        texto, titulo, chave, modelo, modelo_fallback, pular_principal=pular_principal,
    )
    tipo_documento, premissas, projecoes, riscos, motivo_premissas = _extrair_premissas_projecoes_raw(
        texto, titulo, chave, modelo, modelo_fallback, pular_principal=pular_principal,
    )
    pos_narrativa_falhou = bool(motivo_dados or motivo_premissas)

    tem_estrutura_acoes = bool(tipo_documento or premissas or projecoes or riscos or preco_alvo or recomendacao)
    gate_detalhe = {"premissas": [], "projecoes": {}, "riscos": []}
    gate_executou = bool(premissas or projecoes or riscos)
    if gate_executou:
        premissas, projecoes, riscos, gate_detalhe = verificar_e_filtrar_premissas(
            texto, titulo, link, premissas, projecoes, riscos,
            chave, modelo, modelo_fallback, pular_principal=pular_principal,
        )
        tem_estrutura_acoes = bool(tipo_documento or premissas or projecoes or riscos or preco_alvo or recomendacao)
        pos_narrativa_falhou = pos_narrativa_falhou or _gate_falhou_por_cota(gate_detalhe)

    if pos_narrativa_falhou:
        # falha TECNICA (cota/indisponibilidade) em alguma das chamadas -
        # nunca cacheia como concluido (ver data/ia_cache.py:
        # obter_resumo_com_cache, que so' olha o campo 'resumo' de topo) e
        # nunca grava nada parcial - uma proxima chamada reprocessa esta
        # mesma etapa (dados estruturados + premissas + gate) inteira de
        # novo, nunca so' um pedaco (mesmo bundle de sempre).
        return {"resumo": None, "motivo_indisponivel": "cota", "preco_alvo": None, "recomendacao": None}

    # So' atualiza preco_alvo/recomendacao agora (o resumo em si ja' foi
    # salvo na geracao original da etapa 1, com preco_alvo/recomendacao
    # None na epoca - esta chamada e' exatamente a que acerta esses 2
    # campos, sem nunca re-escrever o texto do resumo).
    store.salvar_resumo(link, resumo_cacheado, modelo_cacheado, preco_alvo=preco_alvo, recomendacao=recomendacao)

    if tem_estrutura_acoes:
        tickers_todos = classificacao.classificar_documento(tickers, texto)["tickers_todos"]
        projecoes_para_salvar = dict(projecoes)
        if gate_executou:
            projecoes_para_salvar["_gate"] = gate_detalhe
        store.salvar_premissas(
            link, casa=casa, titulo=titulo, tickers=tickers_todos,
            data_publicacao=data_publicacao, tipo_documento=tipo_documento,
            premissas=premissas, projecoes=projecoes_para_salvar, riscos=riscos,
            recomendacao=recomendacao, preco_alvo=preco_alvo, modelo=modelo_cacheado,
        )

    return {"resumo": True, "motivo_indisponivel": None, "preco_alvo": preco_alvo, "recomendacao": recomendacao}


def obter_resumo(
    link: str, titulo: str, extrator_texto=None, casa: str = "", tipo: str = "",
    tickers: list = None, data_publicacao: str = None,
) -> dict:
    """Resumo de um relatorio: extrai texto+resume via Groq e grava no
    Supabase (upsert pelo link, ja existente na tabela - ver
    store.salvar_resumo). Quem chama deve conferir antes se o item ja tem
    resumo salvo (rel.get('resumo')) pra nao gastar cota de IA a toa -
    isso cobre o caso normal (item ja' coletado ha' um tempo); o cache
    GLOBAL abaixo (ver data/ia_cache.py) cobre a janela estreita onde
    dois usuarios abrem o MESMO item NOVO (ainda sem resumo salvo) quase
    ao mesmo tempo - sem isso, os dois gerariam (e gastariam cota) em
    paralelo.

    extrator_texto: funcao (link)->(texto, motivo_falha) pra casas que nao
    podem usar o download generico da pagina publica (ex: XP, onde o
    conteudo pago fica na mesma pagina do trecho aberto - ver
    CASAS[i]['extrator_texto'] em data/research/__init__.py). None usa o
    generico (obter_texto_relatorio, baixa a pagina do link).

    casa/tipo: repassados pra resumir_com_groq so' pra ajustar a
    priorizacao do resumo (ver _detectar_foco) - opcionais, "" usa o
    prompt generico.

    tickers/data_publicacao: so' usados pra gravar na biblioteca
    PERMANENTE (ver _gerar_resumo/store.salvar_premissas) o metadado
    minimo que identifica o documento depois que a linha perecivel de
    research_itens for apagada - nunca afetam o resumo narrativo nem o
    cache. Quem chama normalmente ja tem isso no dict do item (rel.get
    ('tickers')/rel.get('data')).

    Retorna {resumo, motivo_indisponivel, preco_alvo, recomendacao};
    resumo=None se qualquer etapa falhar (nao grava nada nesse caso).
    preco_alvo/recomendacao vem de _extrair_dados_estruturados (so' pra
    tipo ACOES) - None quando nao se aplica ou nao foi identificado no
    texto, nunca um valor inventado.

    Correcao de cache 2026-12-17 (ver data/ia_cache.py:
    chave_research_pos_narrativa/_gerar_pos_narrativa acima): o RESUMO
    NARRATIVO (etapa 1) e o ESTAGIO POS-NARRATIVO (dados estruturados +
    premissas/projecoes/riscos + gate de verificacao, etapas 2-4, so'
    existem pra tipo ACOES) agora sao cacheados em 2 entradas
    INDEPENDENTES - uma falha de cota nas etapas posteriores nunca mais
    bloqueia nem forca reprocessar um resumo narrativo ja' bem sucedido,
    e uma proxima chamada reprocessa SO' as etapas posteriores (nunca
    re-chama a IA pro resumo narrativo, que fica cacheado pra sempre
    assim que tiver sucesso 1a vez - mesmo contrato de antes). No caminho
    feliz (as 4 chamadas funcionam de primeira), o custo em chamadas Groq
    continua EXATAMENTE o mesmo de antes: `pos_ja_processada` reaproveita
    o resultado que _gerar_resumo JA' calculou nesta mesma chamada, sem
    nunca chamar a IA de novo so' pra preencher o 2o cache."""
    pos_ja_processada: dict = {}

    def _gerar_narrativa():
        resultado_bruto = _gerar_resumo(link, titulo, extrator_texto, casa, tipo, tickers, data_publicacao)
        if resultado_bruto.get("resumo"):
            # _gerar_resumo (quando roda de verdade - cache da etapa 1 em
            # MISS) ja' executa as 4 chamadas Groq de ponta a ponta nesta
            # MESMA passada - guarda o resultado do estagio pos-narrativo
            # pra _gerar_pos_fn abaixo reaproveitar, sem chamar a IA de
            # novo so' pra persistir no 2o cache.
            pos_ja_processada["ok"] = bool(resultado_bruto.get("pos_narrativa_ok", True))
            pos_ja_processada["preco_alvo"] = resultado_bruto.get("preco_alvo")
            pos_ja_processada["recomendacao"] = resultado_bruto.get("recomendacao")
        return resultado_bruto

    resultado = ia_cache.obter_resumo_com_cache(
        ia_cache.chave_research(link), link, "research", _gerar_narrativa,
    )

    if not resultado.get("resumo") or tipo not in _TIPOS_COM_DADOS_ESTRUTURADOS:
        # sem resumo narrativo (etapa 1 falhou) nao ha' nada posterior pra
        # tentar; tipos fora de _TIPOS_COM_DADOS_ESTRUTURADOS (MACRO,
        # NEWSLETTER, LIVE etc) nunca tiveram etapa posterior nenhuma -
        # mesmo comportamento de sempre, sem round-trip extra no cache.
        return resultado

    def _gerar_pos_fn():
        if "ok" in pos_ja_processada:
            if pos_ja_processada["ok"]:
                return {
                    "resumo": True, "motivo_indisponivel": None,
                    "preco_alvo": pos_ja_processada.get("preco_alvo"),
                    "recomendacao": pos_ja_processada.get("recomendacao"),
                }
            # a etapa 1 RODOU DE VERDADE nesta mesma chamada e o estagio
            # pos-narrativo ja' falhou tecnicamente dentro dela - nao
            # tenta de novo na mesma respiracao (evitaria gastar o DOBRO
            # de tentativas de cota numa unica chamada de obter_resumo);
            # fica sem cache (nunca 'concluido') pra uma PROXIMA chamada
            # (narrativa ja' cacheada por entao) reprocessar so' esta
            # parte.
            return {"resumo": None, "motivo_indisponivel": "cota", "preco_alvo": None, "recomendacao": None}
        # cache da etapa 1 era HIT (resumo narrativo ja' existia de uma
        # geracao anterior) - dados estruturados/premissas podem estar
        # pendentes (nunca rodaram, ou rodaram e bateram em cota numa
        # geracao anterior, ver docstring de _gerar_pos_narrativa) -
        # reprocessa SO' esta parte, sem tocar no resumo narrativo.
        return _gerar_pos_narrativa(
            link, titulo, extrator_texto, casa, tipo, tickers, data_publicacao,
            resultado["resumo"], resultado.get("modelo"),
        )

    resultado_pos = ia_cache.obter_resumo_com_cache(
        ia_cache.chave_research_pos_narrativa(link), link, ia_cache.ORIGEM_RESEARCH_POS_NARRATIVA,
        _gerar_pos_fn,
    )
    return {
        **resultado,
        "preco_alvo": resultado_pos.get("preco_alvo"),
        "recomendacao": resultado_pos.get("recomendacao"),
    }

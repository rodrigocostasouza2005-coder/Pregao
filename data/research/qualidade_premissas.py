# -*- coding: utf-8 -*-
"""Gate de fidelidade de PREMISSAS/PROJEÇÕES/RISCOS extraídos de research
(Fase 3, módulo M3, 2026-12-14) - fecha um gap real confirmado por leitura
de código nesta missão: o resumo NARRATIVO de um relatório já passa por
`qualidade.validar_fidelidade` antes de ser cacheado/persistido (ver
`resumir.py:_gerar_resumo`), mas `_extrair_premissas_projecoes` (também em
resumir.py) gravava as premissas/projeções/riscos extraídas direto em
`research_premissas` (via `store.salvar_premissas`) SEM NENHUMA checagem
determinística própria contra o texto-fonte - o prompt
(`_PROMPT_PREMISSAS_PROJECOES`) instrui o modelo a nunca inventar, mas
nada no código conferia se o modelo obedeceu. Este módulo fecha esse gap.

POR QUE A ESTRATÉGIA É DIFERENTE DO GATE DO RESUMO (qualidade.py)
------------------------------------------------------------------
O gate do resumo procura cada número/ticker solto em QUALQUER lugar do
texto original (`numeros_sem_base` etc.) porque o resumo é texto livre,
narrativo, sem estrutura. Premissa/projeção/risco aqui são ITENS CURTOS E
INDIVIDUAIS (ex: "crescimento de receita de 15% esperado pro próximo
ano") - achar "15%" em algum lugar do texto não prova nada: o 15% pode
ser margem bruta de outro trimestre. Por isso exigimos uma CITAÇÃO: um
trecho verbatim do texto-fonte que sustente ESPECIFICAMENTE aquela
afirmação (mesmo indicador + mesmo período + mesmo valor, não só o
número batendo em outro contexto).

A citação em si vem de uma chamada adicional à Groq (orquestrada em
`resumir.py:verificar_e_filtrar_premissas` - este módulo não faz
nenhuma chamada de rede/IA, só julga o que já foi citado) - mas o
veredito final NUNCA confia cegamente na alegação da IA de que "está
certo". Toda citação proposta passa por 3 checagens determinísticas,
em Python puro, antes de qualquer afirmação virar VERIFICADA:

1. a citação EXISTE DE VERDADE no texto-fonte (substring real, tolerante
   a acento/maiúscula/espaço) - uma citação fabricada pela IA (trecho
   que soa plausível mas não está literalmente no texto) é o sintoma
   mais claro de alucinação, e também captura "inferência apresentada
   como informação explícita": se a extração original na verdade
   INFERIU algo (combinou 2 fatos, calculou, deduziu) em vez de copiar
   algo dito literalmente, não existe trecho verbatim que sustente a
   combinação específica - a inferência nunca encontra citação real,
   nunca vira VERIFICADA só por isso;
2. os números da afirmação (se houver) batem com os números da citação
   (mesma normalização de `qualidade._normalizar_numero` - pega escala
   errada, sinal trocado, número de outro indicador/período);
3. o período citado (se a afirmação mencionar um) é compatível com o
   período da citação;
4. a métrica/indicador da afirmação é compatível com o indicador citado
   (reaproveita o vocabulário de `qualidade._METRICAS_FINANCEIRAS`).

Qualquer uma dessas falhando de forma CLARA (não apenas "não deu pra
confirmar") reprova a afirmação; falhar de forma AMBÍGUA (ex: citação
não traz nenhum período pra comparar) degrada pra PARCIALMENTE_
SUSTENTADA em vez de reprovar - mesmo espírito conservador de
qualidade.py: nunca inventa um problema que não consegue confirmar, mas
também nunca confirma (VERIFICADA) o que não consegue confirmar de
verdade."""
import re

from .qualidade import (
    _METRICAS_FINANCEIRAS,
    _normalizar_numero,
    _PADRAO_NUMERO_COM_UNIDADE,
    _PALAVRAS_GENERICAS,
    _sem_acento,
    _tokens_conteudo,
)

# -------------------------------------------------------------------
# Os 4 estados (contrato do pedido do Rodrigo, Fase 3/M3) - por
# afirmação INDIVIDUAL, nunca um veredito único pro item extraído
# inteiro (ex: a lista de premissas pode ter 1 VERIFICADA e 1
# NAO_SUSTENTADA ao mesmo tempo).
# -------------------------------------------------------------------
VERIFICADA = "VERIFICADA"
PARCIALMENTE_SUSTENTADA = "PARCIALMENTE_SUSTENTADA"
NAO_SUSTENTADA = "NAO_SUSTENTADA"
CONTRADITORIA = "CONTRADITORIA"

# Status que sobrevivem à persistência em research_premissas (ver
# resumir.py:_aplicar_filtro_gate) - NAO_SUSTENTADA/CONTRADITORIA nunca
# chegam a store.salvar_premissas.
STATUS_PERSISTIVEIS = {VERIFICADA, PARCIALMENTE_SUSTENTADA}

# Só este status entra automaticamente na comparação Research x Modelo
# (ver data/coordenador_central/premissas_operacional.py) - PARCIALMENTE_
# SUSTENTADA é persistida mas fica marcada como pendente de revisão
# humana (nunca tratada como premissa confirmada por um consumidor
# automático).
STATUS_AUTOMATICO = VERIFICADA

# Ano (19xx/20xx) ou trimestre (ex: "2T26", "1T2026", "3Q24") - cobre o
# vocabulário real de research em português (T de trimestre) e em inglês
# (Q de quarter, usado por casas como BTG/Citi/Goldman neste projeto).
# LIMITAÇÃO CONHECIDA (documentada, não escondida): períodos relativos
# ("próximo ano", "no trimestre que vem") não são capturados aqui - nesse
# caso a checagem de período simplesmente não se aplica (None), nunca
# vira um falso bloqueio por um gap do vocabulário/regex (mesmo princípio
# conservador de qualidade.py:_metrica_mais_proxima).
_PADRAO_PERIODO = re.compile(r"\b(?:19|20)\d{2}\b|\b[1-4][tq]\d{2,4}\b", re.IGNORECASE)


def _citacao_existe_no_texto(citacao: str | None, texto_original: str) -> bool:
    """True SÓ se `citacao` for uma substring real (tolerante a acento/
    maiúscula/espaçamento duplicado) de `texto_original` - nunca confia na
    alegação da IA de que um trecho "está no texto": confere de verdade,
    em Python puro. Citação vazia/None nunca "existe".

    Pontuação de BORDA (inicio/fim) e' removida antes da comparacao -
    achado real, validado com Groq de verdade nesta missao (2026-12-14):
    o modelo as vezes corta a citacao no meio de uma frase e troca a
    pontuacao de fronteira (ex: copia ate' "...na receita." com ponto
    final, quando o texto original tem "...na receita," com virgula,
    porque a frase continua com outro numero logo depois) - o CONTEUDO
    citado e' identico e real, so' a pontuacao de corte diverge. Exigir
    pontuacao EXATA ali rejeitaria citacoes genuinamente fieis so' por
    esse detalhe de corte, o que violaria "o gate nao pode ser
    excessivamente conservador a ponto de rejeitar tudo" (pedido do
    Rodrigo) sem nenhum ganho real de seguranca - a pontuacao de
    fronteira nunca muda o SIGNIFICADO da citacao em si."""
    if not citacao or not citacao.strip():
        return False
    c = re.sub(r"\s+", " ", _sem_acento(citacao)).strip()
    c = c.strip(".,;:!?").strip()
    t = re.sub(r"\s+", " ", _sem_acento(texto_original or ""))
    return bool(c) and c in t


def _numeros(texto: str) -> set:
    return {_normalizar_numero(n) for n in _PADRAO_NUMERO_COM_UNIDADE.findall(texto or "")} - {""}


def _periodos(texto: str) -> set:
    return {p.lower() for p in _PADRAO_PERIODO.findall(texto or "")}


def _metrica_em(texto: str) -> str | None:
    """Métrica financeira conhecida (ver qualidade._METRICAS_FINANCEIRAS)
    mais ESPECÍFICA presente em `texto` (qualquer posição - os itens aqui
    são afirmações curtas, 1 frase, nunca um documento inteiro onde
    posição importaria como em qualidade._metrica_mais_proxima). Em
    empate (ex: "lucro" é substring de "lucro liquido"), prefere o termo
    mais longo/específico - mesmo desempate de qualidade.py. None se
    nenhuma métrica conhecida aparecer (comum e esperado pra premissas
    qualitativas sem nenhum indicador financeiro nomeado, ex: "ganho de
    market share")."""
    norm = _sem_acento(texto or "")
    melhor = None
    for m in _METRICAS_FINANCEIRAS:
        if m in norm and (melhor is None or len(m) > len(melhor)):
            melhor = m
    return melhor


def _estado_numero(afirmacao: str, citacao: str) -> str | None:
    """None (não aplicável - afirmação não cita nenhum número), 'bate'
    (pelo menos 1 número da afirmação aparece, normalizado, na citação),
    'diferente' (citação tem número(s), mas NENHUM bate - sintoma de
    escala errada/sinal trocado/número de outro contexto) ou 'ausente'
    (citação não tem nenhum número pra comparar - evidência mais fraca,
    mas não necessariamente errada)."""
    nums_afirmacao = _numeros(afirmacao)
    if not nums_afirmacao:
        return None
    nums_citacao = _numeros(citacao)
    if nums_afirmacao & nums_citacao:
        return "bate"
    return "diferente" if nums_citacao else "ausente"


def _estado_periodo(afirmacao: str, citacao: str) -> str | None:
    """Mesma semântica de _estado_numero, pro período (ano/trimestre)
    mencionado na afirmação. 'diferente' = a citação menciona
    explicitamente outro período (ex: afirmação fala de 2026, citação só
    tem 2024 - dado real de outro exercício sendo apresentado como se
    fosse a projeção) - mais grave que 'ausente' (citação simplesmente
    não deixa claro a qual período se refere)."""
    periodos_afirmacao = _periodos(afirmacao)
    if not periodos_afirmacao:
        return None
    periodos_citacao = _periodos(citacao)
    if periodos_afirmacao & periodos_citacao:
        return "bate"
    return "diferente" if periodos_citacao else "ausente"


def classificar_afirmacao(
    afirmacao: str, texto_original: str, citacao: str | None,
    contradiz: bool = False, trecho_contradicao: str | None = None,
) -> dict:
    """Classifica UMA afirmação (1 premissa, 1 projeção ou 1 risco) nos 4
    estados do pedido do Rodrigo, a partir da citação proposta pela
    chamada de verificação por IA (ver resumir.py) - mas a decisão final
    é 100% determinística (Python puro), nunca aceita a palavra da IA sem
    conferir.

    `contradiz`/`trecho_contradicao`: a IA pode sinalizar que o
    texto-fonte diz o OPOSTO da afirmação - só vira CONTRADITORIA se o
    `trecho_contradicao` apontado for, ele mesmo, uma citação real
    (checagem determinística igual à citação normal); uma alegação de
    contradição sem respaldo real degrada pra "sem citação" (nunca confia
    cegamente nem numa alegação de contradição).

    Retorna {"status", "motivo" (None se VERIFICADA), "citacao" (a
    citação CONFIRMADA, None se nenhuma foi aceita)}."""
    if contradiz:
        if trecho_contradicao and _citacao_existe_no_texto(trecho_contradicao, texto_original):
            return {
                "status": CONTRADITORIA,
                "motivo": f'texto-fonte contradiz a afirmação: "{trecho_contradicao.strip()}"',
                "citacao": trecho_contradicao.strip(),
            }
        # IA alegou contradição mas o trecho que ela mesma citou como
        # prova não existe literalmente no texto - não confia cegamente
        # na alegação; degrada pra "sem citação" (fluxo normal abaixo
        # decide o resto, tipicamente NAO_SUSTENTADA).
        citacao = None

    if not citacao or not _citacao_existe_no_texto(citacao, texto_original):
        motivo = (
            "nenhuma citação encontrada no texto-fonte pra esta afirmação"
            if not citacao else
            "a citação apontada pela verificação por IA não existe literalmente no "
            "texto-fonte (citação fabricada) - nunca confiamos cegamente na alegação da IA"
        )
        return {"status": NAO_SUSTENTADA, "motivo": motivo, "citacao": None}

    citacao = citacao.strip()

    metrica_afirmacao = _metrica_em(afirmacao)
    metrica_citacao = _metrica_em(citacao)
    metrica_diferente = bool(metrica_afirmacao and metrica_citacao) and not (
        metrica_afirmacao in metrica_citacao or metrica_citacao in metrica_afirmacao
    )
    if metrica_diferente:
        return {
            "status": NAO_SUSTENTADA,
            "motivo": (
                f'indicador da afirmação ("{metrica_afirmacao}") não bate com o indicador '
                f'da citação ("{metrica_citacao}") - possível número de outro indicador: "{citacao}"'
            ),
            "citacao": citacao,
        }

    estado_numero = _estado_numero(afirmacao, citacao)
    if estado_numero == "diferente":
        return {
            "status": NAO_SUSTENTADA,
            "motivo": f'número(s) da afirmação não aparece(m) na citação (possível escala/sinal errado): "{citacao}"',
            "citacao": citacao,
        }

    estado_periodo = _estado_periodo(afirmacao, citacao)
    if estado_periodo == "diferente":
        return {
            "status": NAO_SUSTENTADA,
            "motivo": f'a citação menciona um período diferente do afirmado: "{citacao}"',
            "citacao": citacao,
        }

    # Pelo menos 1 elemento precisa CONFIRMAR de verdade a afirmação
    # (número batendo, período batendo, ou indicador reconhecido em
    # comum) OU, na ausência de número/período/indicador reconhecidos
    # (premissa qualitativa, ex: "ganho de market share em motores
    # industriais"), pelo menos 1 palavra de CONTEUDO real (nunca
    # genérica, ver qualidade._PALAVRAS_GENERICAS - "empresa"/"mercado"/
    # "resultado" etc. não contam) em comum entre afirmação e citação -
    # senão uma citação REAL do texto-fonte, mas sem NENHUMA relação
    # com a afirmação específica (ex: a IA citou outro trecho qualquer só
    # porque "empresa" aparece nos dois), passaria só por ter sido
    # encontrada literalmente no texto (mesmo achado real de
    # qualidade.py:causalidade_sem_evidencia, adaptado aqui).
    algo_confirma = (
        estado_numero == "bate" or estado_periodo == "bate"
        or (metrica_afirmacao is not None and metrica_citacao is not None and not metrica_diferente)
    )
    tokens_afirmacao = _tokens_conteudo(afirmacao) - _PALAVRAS_GENERICAS
    tokens_citacao = _tokens_conteudo(citacao) - _PALAVRAS_GENERICAS
    tem_overlap_real = bool(tokens_afirmacao & tokens_citacao)
    if not algo_confirma and not tem_overlap_real:
        return {
            "status": NAO_SUSTENTADA,
            "motivo": (
                "citação real no texto-fonte, mas sem nenhum elemento em comum com a "
                f'afirmação (nem número, nem período, nem palavra de conteúdo relevante): "{citacao}"'
            ),
            "citacao": citacao,
        }

    if estado_numero == "ausente" or estado_periodo == "ausente":
        partes = []
        if estado_numero == "ausente":
            partes.append("a citação não traz nenhum número comparável")
        if estado_periodo == "ausente":
            partes.append("o período não fica claro na citação")
        return {
            "status": PARCIALMENTE_SUSTENTADA,
            "motivo": f'{" e ".join(partes)} - evidência textual existe mas não confirma 100%: "{citacao}"',
            "citacao": citacao,
        }

    return {"status": VERIFICADA, "motivo": None, "citacao": citacao}

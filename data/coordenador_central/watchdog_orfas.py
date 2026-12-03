# -*- coding: utf-8 -*-
"""Watchdog automático de análises órfãs do Comitê (`coordenador_analises`).

## Contexto do gap (ver docs/auditoria-comite-drift-check-20261201.md, seção
2.1, e docs/auditoria-coordenador-analises-orfas-20261113.md)

`iniciar_analise` (persistencia.py) grava uma linha `EM_ANDAMENTO` ANTES de
rodar qualquer especialista; se o processo que a criou morrer/travar no meio
(ex.: deploy derrubando o worker, OOM, crash não tratado), nunca mais existe
um chamador vivo que invoque `concluir_analise` pra ela - a linha fica
`EM_ANDAMENTO` pra sempre. `scripts/encerrar_analises_orfas.py` resolve isso
manualmente (dry-run por padrão, só escreve com `--aplicar --confirmo`,
decisão deliberada: alterar dado real de produção exige aprovação explícita
do Rodrigo por missão) mas nunca foi executado com `--aplicar` - o gap
seguia real: nada no código fecha essas linhas automaticamente.

Este módulo extrai a lógica CORE já validada naquele script (localizar +
fechar) pra um lugar reaproveitável por dois chamadores:

1. `scripts/encerrar_analises_orfas.py` - uso excepcional, manual, sob
   aprovação explícita do Rodrigo, com `--limiar-horas` configurável pelo
   operador (mantém sua própria interface de CLI; só delega a consulta/
   fechamento pra aqui, não duplica).
2. `executar_watchdog()` abaixo - chamado automaticamente no início de cada
   ciclo de `jobs/comite_noturno.py`, ANTES de iniciar novas análises. Não é
   um acesso novo a produção: `comite_noturno.py` já escreve rotineiramente
   em `coordenador_analises` (é quem cria as linhas, via
   `data.coordenador_central.fluxos.analisar_ticker`) - fechar uma linha que
   uma rodada anterior do MESMO job deixou travada, com critério objetivo e
   conservador, é a mesma classe de escrita que o job já faz, não uma nova
   categoria de risco.

## Critério de "órfã" (fixo, não configurável por ambiente/CLI)

`EM_ANDAMENTO` com `iniciado_em` mais antigo que `TIMEOUT_WATCHDOG_ORFAS_SEG`
abaixo - alinhado com `data.coordenador_central.fluxos._TIMEOUT_GRUPO_PRINCIPAL_SEG`
(240s, o timeout real usado por `analisar_ticker` pro grupo principal de
especialistas) multiplicado por `MARGEM_MULTIPLICADOR_TIMEOUT` (4x) = 960s
(16min) de margem de segurança:

- Pior caso teórico sequencial em `data.coordenador_central.fluxos.analisar_ticker`
  (threshold revisado pra 960s em 2026-12-03, junto da ativação de
  `SINTESE_IA_COMITE_ATIVA=true` no `comite-noturno.yml` - era 720s/3x
  quando só o caminho sem IA era real em produção; o número antigo de
  ~150s, anterior a isso, era resquício de um comentário em
  `scripts/encerrar_analises_orfas.py` de quando o grupo principal tinha
  timeout de 30s, antes da PR #314 mudar pra 240s, e foi copiado pra lá sem
  recalcular):
  - Sem síntese IA: model_builder (30s, timeout padrão do executor) +
    valuation_reviewer (30s) + grupo principal (240s) = ~300s (5min) no
    pior caso. 960s é ~3.2x esse pior caso TEÓRICO (nunca observado na
    prática).
  - Com síntese IA (`sintese_ia=True`, caminho real de produção a partir de
    2026-12-03): os ~300s acima + até ~120s de `_anexar_sintese_ia` (2
    chamadas Groq com fallback) = ~420s (7min) no pior caso. 960s é ~2.3x
    esse pior caso TEÓRICO - margem deliberadamente maior que a conta
    recalculada em 2026-12-02 (que dava ~1.7x com 720s) porque, na data
    desta revisão, o caminho com IA real em produção ainda não tinha
    nenhuma execução medida (amostra de 100 análises abaixo é toda
    `sintese_ia=False`) - sem dado real de duração com IA, a margem teórica
    foi alargada em vez de mantida apertada.
- Amostra real de 100 análises `CONCLUIDA`, todas sem síntese IA (ver
  `docs/auditoria-coordenador-analises-orfas-20261113.md`): `duracao_ms`
  entre 3842ms e 21047ms (média ~10.1s) - 960s é ~46x a execução real mais
  lenta já observada (essa margem empírica só cresceu com o aumento do
  threshold). Ainda não há amostra real de duração com síntese IA ativa -
  revisitar este número depois que `jobs/comite_noturno.py` acumular
  algumas rodadas reais com `sintese_ia=True`.
- Deliberadamente menor que o `--limiar-horas` default do script manual
  (2h): aquele script é operado por humano, sob demanda, sem pressa; este
  watchdog roda automaticamente e sem revisão por execução - fechar a órfã
  mais rápido (ainda com margem de ~2.3x o pior caso teórico com síntese IA
  e ~46x o pior caso real observado) reduz o tempo em que o painel mostra
  uma análise "presa" sem necessidade, sem introduzir risco real de fechar
  uma análise genuinamente em andamento (nenhuma execução real já medida
  passou de 21s).

Nunca um status novo (`EXPIRADA` etc.) - usa `ERRO`, já existente no
contrato de status (ver `sql/coordenador_central.sql`), com o motivo
detalhado na coluna `erro` já existente, deixando claro que foi o watchdog
automático que fechou, nunca um resultado real de análise (nunca preenche
`resultado` - não existe mais o dado real de quando a análise rodou;
inventar um resultado seria pior que deixar `None`, mesmo princípio já
seguido pelo script manual)."""

from datetime import datetime, timedelta, timezone

from data.coordenador_central.fluxos import _TIMEOUT_GRUPO_PRINCIPAL_SEG
from data.coordenador_central.persistencia import concluir_analise
from data.supabase_client import obter_cliente

_TABELA_ANALISES = "coordenador_analises"

MARGEM_MULTIPLICADOR_TIMEOUT = 4
TIMEOUT_WATCHDOG_ORFAS_SEG = _TIMEOUT_GRUPO_PRINCIPAL_SEG * MARGEM_MULTIPLICADOR_TIMEOUT  # 960s (16min)

_MOTIVO_FECHAMENTO_WATCHDOG = (
    "FECHAMENTO_AUTOMATICO_WATCHDOG: linha travada em EM_ANDAMENTO além de "
    f"{TIMEOUT_WATCHDOG_ORFAS_SEG}s ({TIMEOUT_WATCHDOG_ORFAS_SEG / 60:.0f}min) - limiar muito "
    "acima de qualquer execução real observada (ver data/coordenador_central/watchdog_orfas.py "
    "para o critério completo). Encerrada AUTOMATICAMENTE pelo watchdog do Comitê em {quando} - "
    "isto NUNCA é um resultado real da análise, só a confirmação de que o processo que a criou "
    "morreu/travou no meio e nunca chamou concluir_analise. Causa raiz do incidente original de "
    "2026-11-05 (UPDATE final falhava por ausência de serialização de date/datetime no resultado "
    "jsonb) já corrigida em produção (commit 4aa50a8); este watchdog cobre qualquer travamento "
    "futuro de outra causa (processo morto, crash, deploy no meio da execução etc.), não só "
    "aquele incidente específico."
)


def _agora_utc():
    return datetime.now(timezone.utc)


def _parse_iso(valor):
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


def localizar_orfas(cliente, limiar_segundos: float) -> list:
    """SELECT puro - nunca escreve. Devolve as linhas `EM_ANDAMENTO` com
    `iniciado_em` mais antigo que `limiar_segundos` atrás de agora, mais
    antiga primeiro. Reaproveitada por `scripts/encerrar_analises_orfas.py`
    (modo manual, limiar em horas convertido pra segundos pelo chamador) e
    por `executar_watchdog` (modo automático, limiar fixo em segundos)."""
    corte = (_agora_utc() - timedelta(seconds=limiar_segundos)).isoformat()
    resp = (
        cliente.table(_TABELA_ANALISES).select(
            "id,ticker,tipo_fluxo,status,iniciado_em,duracao_ms,erro"
        )
        .eq("status", "EM_ANDAMENTO")
        .lt("iniciado_em", corte)
        .order("iniciado_em", desc=False)
        .execute()
    )
    return resp.data or []


def encerrar_orfas(orfas: list, motivo_builder) -> list:
    """Fecha (status=ERRO) cada linha de `orfas` via `concluir_analise` (já
    testado, já tem retry + fallback mínimo embutido - ver persistencia.py).
    `motivo_builder(linha) -> str` devolve o texto final da coluna `erro`.
    Nunca deleta a linha, nunca inventa `resultado`. Devolve lista de
    `(linha, ok)` na mesma ordem de `orfas` (ok=True só se `concluir_analise`
    confirmou alguma escrita, completa ou fallback mínimo)."""
    resultados = []
    for linha in orfas:
        ok = concluir_analise(
            linha["id"], status="ERRO",
            erro=motivo_builder(linha),
            duracao_ms=None,
        )
        resultados.append((linha, ok))
    return resultados


def executar_watchdog(cliente=None, *, limiar_segundos: float = None) -> dict:
    """Ponto de entrada automático - chamado no início de
    `jobs/comite_noturno.py:executar()`, antes de qualquer análise nova da
    rodada. Seguro por desenho: nunca lança (qualquer falha de consulta é
    capturada e reportada como `disponivel=False`, nunca propagada pro
    chamador), nunca toca uma análise dentro do timeout, só fecha o que já
    tem a margem de segurança documentada no topo deste módulo.

    Devolve um dict de telemetria pro log do job:
    `{"disponivel": bool, "encontradas": N, "encerradas": N, "falhas": N}`.
    `disponivel=False` (Supabase indisponível ou consulta falhou) sempre
    vem com os 3 contadores em 0 - degrada silenciosamente, mesmo padrão
    do resto do módulo `persistencia.py`."""
    limiar = TIMEOUT_WATCHDOG_ORFAS_SEG if limiar_segundos is None else limiar_segundos
    cliente = cliente if cliente is not None else obter_cliente()
    if cliente is None:
        return {"disponivel": False, "encontradas": 0, "encerradas": 0, "falhas": 0}

    try:
        orfas = localizar_orfas(cliente, limiar)
    except Exception as exc:
        print(f"[watchdog_orfas] falha ao consultar análises órfãs: {exc!r}")
        return {"disponivel": False, "encontradas": 0, "encerradas": 0, "falhas": 0}

    if not orfas:
        return {"disponivel": True, "encontradas": 0, "encerradas": 0, "falhas": 0}

    quando = _agora_utc().isoformat()
    resultados = encerrar_orfas(
        orfas, motivo_builder=lambda linha: _MOTIVO_FECHAMENTO_WATCHDOG.format(quando=quando),
    )
    sucesso = sum(1 for _linha, ok in resultados if ok)
    falha = len(resultados) - sucesso

    print(
        f"[watchdog_orfas] {len(orfas)} análise(s) órfã(s) encontrada(s) "
        f"(EM_ANDAMENTO há mais de {limiar:.0f}s) - {sucesso} encerrada(s) automaticamente, "
        f"{falha} falha(s) ao encerrar."
    )
    for linha, ok in resultados:
        idade_min = (_agora_utc() - _parse_iso(linha["iniciado_em"])).total_seconds() / 60
        print(
            f"  [watchdog_orfas] id={linha['id']} ticker={linha.get('ticker')} "
            f"idade={idade_min:.1f}min -> {'OK' if ok else 'FALHOU (ver log acima)'}"
        )
    return {"disponivel": True, "encontradas": len(orfas), "encerradas": sucesso, "falhas": falha}

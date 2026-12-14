# -*- coding: utf-8 -*-
"""Aba SAUDE DOS DADOS - monitoramento real dos coletores do PREGAO
(FASE 2 da auditoria 2026-10-09, ver PROGRESSO.md/BACKLOG.md). Isolada
de proposito (so' le data/saude_dados.py) - nao compartilha estado nem
import de UI com nenhuma outra aba, pra nao conflitar com sessoes que
estejam tocando RESEARCH/CALENDARIO/NEWS ao mesmo tempo.

Diferente do painel DIAGNOSTICO DE FONTES (app.py, dentro de CONFIG):
aquele testa reachability AO VIVO sob clique, sem persistir nada; este
mostra o HISTORICO real de tentativas (quando rodou, deu certo,
persistiu, quantos registros novos) - complementares, nao substitutos."""

import streamlit as st

from data import coletores_status, saude_dados
from data import market_researcher as mr
from ui import design_system

# Cor por estado de SAUDE DE COLETOR (nao migrado para design_system.classe_sinal):
# classe_sinal() decide "alta"/"baixa" por SINAL NUMERICO (valor >= 0), a
# mesma semantica de "preco subiu ou caiu" usada em todo o resto do app
# (ver docstring de ui/design_system.py, secao "Indicador positivo/
# negativo"). O estado de um coletor nao e' um numero com sinal - e' uma
# categoria (SUCESSO/PARCIAL/FALHA/NAO_COMPROVADO, 4 grupos, nao 2) que já
# vem pronta de data/saude_dados.py (codigo_estado). Forcar isso em
# classe_sinal() exigiria inventar um "valor numerico" fake so' pra
# escolher alta/baixa, perdendo os estados intermediarios (alerta/cinza)
# que esta tela depende de distinguir (ex: "parcial"/"desatualizado" !=
# "falhou" != "nunca rodou" - ver docstring do modulo). As classes CSS em
# si (.alta/.baixa/.alerta/.cinza/.neutro) sao as MESMAS do design system
# (style.css, compartilhadas por todo o app) - só o mapeamento
# estado->classe é específico desta tela, por ser uma semântica diferente.
_COR_POR_ESTADO = {
    "SUCESSO_COM_NOVIDADE": "alta",
    "SUCESSO_SEM_NOVIDADE": "alta",
    "PARCIAL": "alerta",
    "DADOS_DESATUALIZADOS": "alerta",
    "FALHA_EXECUCAO": "baixa",
    "FALHA_PERSISTENCIA": "baixa",
    "FONTE_INDISPONIVEL": "baixa",
    "NAO_COMPROVADO": "cinza",
    "NUNCA_EXECUTADO": "cinza",
    # AGUARDANDO_USO (investigacao 2026-11-19, data/saude_dados.py:
    # _COLETORES_SOB_DEMANDA_SEM_CRON) - deliberadamente NEM "alta" (nao
    # sabemos o estado AGORA, so' que deu certo no passado) NEM "cinza"
    # (ha' sim evidencia de sucesso real, diferente de NAO_COMPROVADO/
    # NUNCA_EXECUTADO) - "neutro" e' a cor honesta pra "sem uso recente,
    # sem alarme".
    "AGUARDANDO_USO": "neutro",
}

# Mesma razão acima (estado categórico, não sinal numérico) - não migrado
# para classe_sinal().
_COR_POR_ESTADO_CONSUMO = {
    "CONSUMO_COM_ITENS": "alta",
    "CONSUMO_SEM_ITENS": "alerta",
    "CONSUMO_DESCONHECIDO": "cinza",
}


def _idade_formatada(iso_ts: str | None) -> str:
    if not iso_ts:
        return "—"
    from datetime import datetime, timezone
    ts = datetime.fromisoformat(iso_ts)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    horas = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
    if horas < 1:
        return f"há {int(horas * 60)}min"
    if horas < 48:
        return f"há {horas:.0f}h"
    return f"há {horas / 24:.0f}d"


def render_saude_dados():
    st.markdown('<div class="painel-titulo">SAÚDE DOS DADOS</div>', unsafe_allow_html=True)
    st.markdown(
        "<div class='cinza' style='font-size:0.7rem; margin-bottom:0.6rem;'>"
        "Estado real de cada coletor — última tentativa, último sucesso "
        "confirmado e registros novos. Nunca mostra dado antigo como se "
        "fosse atual; coletor sem evidência suficiente aparece como tal, "
        "nunca como 'OK' por omissão.</div>",
        unsafe_allow_html=True,
    )

    if st.button("ATUALIZAR", key="saude_dados_atualizar"):
        st.cache_data.clear()
        # Memória operacional persistente (sql/market_researcher_achados.sql):
        # só grava no clique explícito do usuário, nunca a cada rerun da
        # página - evita escrita repetida no Supabase sem necessidade.
        # Melhor esforço: falha de persistência aqui não pode impedir o
        # resto do painel de atualizar.
        resultado_registro = mr.registrar_achados_atuais()
        if not resultado_registro["ok"] and resultado_registro.get("motivo") != "Supabase indisponível":
            st.caption(f"Memória operacional não pôde ser atualizada: {resultado_registro.get('motivo')}")

    # Diagnostico de infraestrutura (achado real, missao coletores
    # 2026-10-13): antes desta checagem, uma tabela `coletores_status`
    # ausente/inacessivel no Supabase de producao (mesma classe de bug ja'
    # confirmada em `eventos_resultados`, PGRST205, commit 4c17876) e um
    # coletor que genuinamente nunca rodou eram 100% indistinguiveis na
    # UI - os dois apareciam como "Nunca executado"/"Nao comprovado" sem
    # nenhum aviso de QUAL e' o caso. Mostrado so' quando o diagnostico
    # falha (nunca um "tudo OK" extra na tela comum).
    #
    # Continuacao 2026-10-13: `disponivel` deixou de ser um binario
    # False/None - agora distingue TABELA_AUSENTE (migração pendente,
    # vermelho) de CREDENCIAL_OU_CONEXAO (tabela pode já existir, erro
    # é outro - amarelo) de ERRO_DESCONHECIDO (amarelo, causa não
    # identificável só pelo texto do erro). Antes, os 2 últimos casos
    # acendiam o MESMO vermelho de "tabela ausente", levando a rodar
    # uma migração que não resolveria nada.
    disponivel = saude_dados.diagnostico_infraestrutura()
    if disponivel == coletores_status.TABELA_AUSENTE:
        st.error(
            "Tabela **coletores_status** não encontrada no Supabase de produção "
            "(erro real do Postgrest compatível com tabela/schema ausente, ex. "
            "`PGRST205: Could not find the table`). Os coletores abaixo marcados "
            "'Nunca executado'/'Não comprovado' podem estar rodando normalmente por "
            "baixo — este painel só não consegue LER nem GRAVAR o histórico de "
            "tentativas. Ação: copie o conteúdo de `sql/coletores_status.sql` e "
            "rode no **SQL Editor** do projeto Supabase de produção certo (migração "
            "idempotente — `create table if not exists`, não apaga nada existente)."
        )
    elif disponivel == coletores_status.TABELA_CREDENCIAL_OU_CONEXAO:
        st.warning(
            "A consulta à tabela **coletores_status** falhou com um erro de "
            "**credencial/autorização ou de conexão** (API key inválida/errada, JWT, "
            "RLS bloqueando por role errada, ou timeout/DNS/SSL) — **não** é tabela "
            "ausente; rodar a migração não resolve isto. Ação: em 'Manage app' → "
            "'Secrets' do Streamlit Cloud, confira se `supabase.url` e "
            "`supabase.secret_key` apontam para o projeto Supabase de produção "
            "correto e usam a **secret key** (nunca a anon/public key), e confirme "
            "que o projeto Supabase está no ar."
        )
    elif disponivel == coletores_status.TABELA_ERRO_DESCONHECIDO:
        st.warning(
            "A consulta à tabela **coletores_status** falhou por um motivo que não "
            "bate com 'tabela ausente' nem com 'credencial/conexão' — ainda é um "
            "erro real, só não identificável automaticamente pelo texto. Ação: veja "
            "o erro completo em 'Manage app' → 'Logs' do Streamlit Cloud, procurando "
            "por `[coletores_status] tabela_disponivel`."
        )
    elif disponivel is None:
        st.warning(
            "Supabase indisponível neste momento (sem credencial configurada ou "
            "banco fora do ar) — não foi possível checar o histórico real de "
            "tentativas de nenhum coletor."
        )

    painel = saude_dados.obter_painel_saude()

    # MARKET RESEARCHER (data/market_researcher.py): mesmo painel acima,
    # priorizado por impacto (crítico + mais grave primeiro) - achados
    # acionáveis, não um painel novo. [] quando não há nada que precise
    # de atenção (nunca lista coletor saudável aqui).
    achados = mr.achados_qualidade_coletores()
    if achados:
        with st.container(border=True):
            st.markdown(
                "<div class='baixa' style='font-weight:600; letter-spacing:0.05em; "
                "font-size:0.72rem; margin-bottom:0.3rem;'>MARKET RESEARCHER — ACHADOS PRIORIZADOS"
                f" ({len(achados)})</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                "<div class='cinza' style='font-size:0.65rem; margin-bottom:0.4rem;'>"
                "Mesmos dados da tabela abaixo, ordenados por impacto — crítico (afeta Cotações/"
                "Notícias/Macro/CVM/Radar/Morning Call) e mais grave primeiro.</div>",
                unsafe_allow_html=True,
            )
            for achado in achados[:10]:
                cor = _COR_POR_ESTADO.get(achado["codigo_estado"], "neutro")
                marca_critico = " <span class='baixa'>[CRÍTICO]</span>" if achado["critico"] else ""
                erro = (achado["evidencia"].get("ultimo_erro") or "").strip()
                detalhe_erro = f" — {erro}" if erro else ""
                # Memória operacional (sql/market_researcher_achados.sql):
                # desde quando esse achado específico vem ocorrendo, se já
                # foi registrado pelo menos 1x (clique em ATUALIZAR) - None
                # (banco indisponível ou nunca registrado) não aparece,
                # nunca inventa "desde sempre".
                historico = mr.historico_achado(achado["coletor"], achado["categoria"], achado["codigo_estado"])
                memoria = ""
                if historico and historico.get("ocorrencias", 1) > 1:
                    desde = str(historico.get("primeira_ocorrencia_em") or "")[:10]
                    memoria = f" <span class='cinza'>({historico['ocorrencias']}x desde {desde})</span>"
                st.markdown(
                    f"<div style='padding:3px 0; font-size:0.72rem;'>"
                    f"<span class='neutro'>{achado['coletor']}</span> ({achado['categoria']}){marca_critico}: "
                    f"<span class='{cor}'>{achado['rotulo_estado']}</span>{detalhe_erro}{memoria}</div>",
                    unsafe_allow_html=True,
                )
            if len(achados) > 10:
                st.caption(f"+{len(achados) - 10} achado(s) adicional(is) — veja o detalhamento por categoria abaixo.")

    categorias = {}
    for item in painel:
        categorias.setdefault(item["categoria"], []).append(item)

    for categoria, itens in categorias.items():
        with st.container(border=True):
            st.markdown(
                f"<div class='alerta' style='font-weight:600; letter-spacing:0.05em; "
                f"font-size:0.72rem; margin-bottom:0.3rem;'>{categoria.upper()}</div>",
                unsafe_allow_html=True,
            )
            linhas_html = ""
            for item in itens:
                cor = _COR_POR_ESTADO.get(item["codigo_estado"], "neutro")
                status_bruto = item.get("status_bruto") or {}
                ultimo_sucesso = _idade_formatada(status_bruto.get("ultimo_sucesso_em"))
                ultima_tentativa = (
                    _idade_formatada(status_bruto.get("ultima_tentativa_em"))
                    if item["instrumentado"] else "não instrumentado"
                )
                registros = status_bruto.get("registros_novos")
                # numero_financeiro_html (design_system): mesmo tratamento
                # visual (tabular-nums + alinhado a' direita) ja' usado em
                # toda coluna numerica de tabela no resto do app (ver
                # docstring de ui/design_system.py, item 3) - so' o VISUAL
                # do numero muda aqui, o valor em si (registros_novos,
                # vindo de data/saude_dados.py) continua intocado.
                registros_fmt = (
                    "—" if registros is None
                    else design_system.numero_financeiro_html(registros, casas=0)
                )
                linhas_html += (
                    "<tr>"
                    f"<td style='text-align:left;' class='neutro'>{item['nome']}</td>"
                    f"<td style='text-align:left;' class='cinza'>{item['fonte']}</td>"
                    f"<td class='{cor}'>{item['rotulo_estado']}</td>"
                    f"<td class='cinza'>{ultima_tentativa}</td>"
                    f"<td class='cinza'>{ultimo_sucesso}</td>"
                    f"<td class='cinza'>{registros_fmt}</td>"
                    "</tr>"
                )
            st.markdown(
                f"""
                <div style="overflow-x:auto; overflow-y:hidden;">
                <table style="width:100%; border-collapse:collapse;">
                <thead><tr>
                    <th style="text-align:left;" class="cinza">COLETOR</th>
                    <th style="text-align:left;" class="cinza">FONTE</th>
                    <th class="cinza">ESTADO</th>
                    <th class="cinza">ÚLTIMA TENTATIVA</th>
                    <th class="cinza">ÚLTIMO SUCESSO</th>
                    <th class="cinza">REGISTROS NOVOS</th>
                </tr></thead>
                <tbody>{linhas_html}</tbody>
                </table>
                </div>
                """,
                unsafe_allow_html=True,
            )
            # 1 st.markdown SO' pra todas as legendas da categoria (nao 1
            # por item): bug real corrigido, 2026-10-10 (confirmado por
            # screenshot real do Playwright) - varias chamadas separadas
            # de st.markdown, uma por item, renderizavam cada uma com
            # ALTURA EFETIVA ZERO entre si (o gap de 0.4rem do bloco
            # vertical do Streamlit nao se aplicava aqui, causa exata nao
            # isolada) e as linhas ficavam sobrepostas/ilegiveis quando
            # havia mais de 1 coletor na mesma categoria (MACRO, RESEARCH).
            # Combinar num unico bloco HTML com margin-top proprio entre
            # linhas resolve de forma determinista, sem depender do
            # espacamento entre elementos do Streamlit.
            legendas_html = "".join(
                f"<div style='margin-top:0.25rem;'>{item['nome']}: frequência esperada — "
                f"{item['frequencia_esperada']}"
                f"{'' if item['instrumentado'] else ' · status derivado só do último dado persistido (coletor ainda não registra tentativas)'}"
                "</div>"
                for item in itens
            )
            st.markdown(
                f"<div class='cinza' style='font-size:0.65rem;'>{legendas_html}</div>",
                unsafe_allow_html=True,
            )

    # Qualidade de campo do coletor "EQUITY (Fundamentos anuais)"
    # (secao 2.1.2, docs/auditoria-valuation-institucional-setores-
    # qualidade-20261211.md, achados 13/14): a tabela acima so' diz se a
    # COLETA (chamada de rede) funcionou - nao se um CAMPO especifico
    # (EBIT, receita, FCO, Total Assets, dividendos, etc.) veio ausente
    # pra um ticker, ou se usou um nome de linha ALTERNATIVO (PR #445)
    # em vez do primario. SOB DEMANDA de proposito (nunca roda sozinho
    # no carregamento da aba - mesmo principio ja' documentado em
    # data/prices.py:obter_fundamentos_avancados de nunca chamar
    # yfinance sem acao explicita do usuario): so' dispara ao clicar,
    # reaproveitando o MESMO cache de 12h que Visao 360/Excel ja usam.
    with st.expander("QUALIDADE DE FUNDAMENTOS ANUAIS — por que um valuation pode ter limitação"):
        st.markdown(
            "<div class='cinza' style='font-size:0.65rem; margin-bottom:0.4rem;'>"
            "Resumo agregado e real, sob demanda (só roda ao clicar — reaproveita o mesmo "
            "cache de 12h da Visão 360/Export Excel, nenhuma chamada de rede nova além dessa). "
            "Mostra quantos dos tickers monitorados (união das watchlists de todos os usuários, "
            "o mesmo universo que o Comitê noturno analisa) ficaram sem um campo específico de "
            "EBIT/receita/Total Assets/FCO/Net Income/dividendos, ou tiveram que usar um nome de "
            "linha alternativo do yfinance em vez do primário — informação que o estado 'coleta "
            "OK' do coletor acima não captura.</div>",
            unsafe_allow_html=True,
        )
        if st.button("VERIFICAR QUALIDADE DE FUNDAMENTOS ANUAIS", key="saude_dados_qualidade_fundamentos"):
            with st.spinner("Consultando fundamentos anuais dos tickers monitorados..."):
                st.session_state["_saude_dados_resumo_fundamentos"] = saude_dados.resumo_qualidade_fundamentos_anuais()

        resumo = st.session_state.get("_saude_dados_resumo_fundamentos")
        if resumo is None:
            st.caption("Ainda não verificado nesta sessão.")
        elif resumo.get("tickers_sem_universo"):
            st.warning(
                "Não foi possível obter a união das watchlists (Supabase indisponível) — "
                "sem universo de tickers monitorados pra testar agora."
            )
        elif not resumo["tickers_testados"]:
            st.caption("Nenhum ticker monitorado (nenhuma watchlist cadastrada ainda).")
        else:
            n = len(resumo["tickers_testados"])
            linhas = []
            # Rotulos legiveis por campo vem de data.saude_dados, nao
            # recriados aqui (mesmo principio de nunca duplicar logica).
            rotulos_campo = saude_dados._ROTULOS_CAMPOS_FUNDAMENTOS_ANUAIS
            for campo, contagem in resumo["por_campo"].items():
                rotulo = rotulos_campo.get(campo, campo)
                ausentes, alternativo = contagem["ausente"], contagem["nome_alternativo"]
                if ausentes:
                    linhas.append(f"<div>{rotulo}: <span class='alerta'>ausente</span> pra {ausentes} dos {n} tickers testados hoje</div>")
                if alternativo:
                    linhas.append(
                        f"<div>{rotulo}: usando <span class='alerta'>nome de linha alternativo</span> "
                        f"(não o primário do yfinance) pra {alternativo} dos {n} tickers testados hoje</div>"
                    )
            if resumo["tickers_sem_nenhum_dado"]:
                linhas.append(
                    f"<div class='baixa'>Sem nenhum dos 7 campos pra: {', '.join(resumo['tickers_sem_nenhum_dado'])} "
                    "(coleta pode ter falhado pra este ticker específico — ver estado do coletor acima)</div>"
                )
            if linhas:
                st.markdown(
                    f"<div style='font-size:0.72rem;'>{''.join(linhas)}</div>", unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f"<div class='alta' style='font-size:0.72rem;'>Todos os 7 campos vieram completos, "
                    f"com o nome de linha primário, pros {n} tickers testados hoje "
                    f"({', '.join(resumo['tickers_testados'])}).</div>",
                    unsafe_allow_html=True,
                )
            moedas_distintas = sorted({m for m in resumo["moedas"].values() if m})
            if len(moedas_distintas) > 1:
                st.caption(
                    f"Moedas distintas entre os tickers testados: {', '.join(moedas_distintas)} "
                    "— reportado como já vem de obter_indicadores, não recalculado aqui."
                )

    # Consumo efetivo (Modulo 1, auditoria 2026-10-22): coleta/persistencia
    # OK nao garante que o dado foi USADO - ver docstring de
    # data/saude_dados.py:obter_painel_consumo. Secao separada de
    # proposito (nunca mistura com o estado de coleta acima: aqui "sem
    # itens" NUNCA pinta vermelho, pode ser filtro editorial legitimo).
    painel_consumo = saude_dados.obter_painel_consumo()
    with st.container(border=True):
        st.markdown(
            "<div class='alerta' style='font-weight:600; letter-spacing:0.05em; "
            "font-size:0.72rem; margin-bottom:0.3rem;'>CONSUMO EFETIVO (MORNING CALL)</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<div class='cinza' style='font-size:0.65rem; margin-bottom:0.4rem;'>"
            "Dado coletado e persistido chegou a aparecer na ÚLTIMA edição publicada? "
            "'Ausente' não significa fonte quebrada — pode ser filtro editorial "
            "legítimo (relevância/dedup/limite).</div>",
            unsafe_allow_html=True,
        )
        linhas_consumo = ""
        for item in painel_consumo:
            cor = _COR_POR_ESTADO_CONSUMO.get(item["codigo_estado"], "neutro")
            data_edicao = item.get("data_edicao") or "—"
            linhas_consumo += (
                "<tr>"
                f"<td style='text-align:left;' class='neutro'>{item['fonte']}</td>"
                f"<td style='text-align:left;' class='cinza'>{', '.join(item['secoes'])}</td>"
                f"<td class='{cor}'>{item['rotulo_estado']}</td>"
                f"<td class='cinza'>{data_edicao}</td>"
                "</tr>"
            )
        st.markdown(
            f"""
            <div style="overflow-x:auto; overflow-y:hidden;">
            <table style="width:100%; border-collapse:collapse;">
            <thead><tr>
                <th style="text-align:left;" class="cinza">FONTE</th>
                <th style="text-align:left;" class="cinza">SEÇÃO NO MORNING CALL</th>
                <th class="cinza">CONSUMO NA ÚLTIMA EDIÇÃO</th>
                <th class="cinza">DATA DA EDIÇÃO</th>
            </tr></thead>
            <tbody>{linhas_consumo}</tbody>
            </table>
            </div>
            """,
            unsafe_allow_html=True,
        )

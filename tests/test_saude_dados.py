# -*- coding: utf-8 -*-
"""Testes da classificacao de SAUDE DOS DADOS (data/saude_dados.py) -
os estados diferenciados pedidos na FASE 2 (sucesso com/sem novidade,
parcial, falha de execucao, falha de persistencia, desatualizado,
fonte indisponivel, nao comprovado/nunca executado). `classificar_estado`
e' funcao pura (sem rede/banco) - testada so' com dicts de entrada.
`obter_painel_saude` e' testado mockando `coletores_status.obter_status`
e os leitores somente-leitura.

Uso: python tests/test_saude_dados.py (python do .venv do projeto)."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.saude_dados as saude_mod

_FALHAS = []


def _checar(nome, condicao, detalhe=""):
    status = "OK" if condicao else "FALHOU"
    print(f"[{status}] {nome} {detalhe}")
    if not condicao:
        _FALHAS.append(nome)
        raise AssertionError(f"{nome} {detalhe}".strip())


def _ha(horas):
    return (datetime.now(timezone.utc) - timedelta(hours=horas)).isoformat()


def test_1_sem_status_e_nunca_executado():
    codigo, _ = saude_mod.classificar_estado(None)
    _checar("1 status None -> NUNCA_EXECUTADO", codigo == "NUNCA_EXECUTADO")


def test_2_execucao_ok_sem_sucesso_nunca_e_nao_comprovado():
    status = {
        "execucao_ok": False,
        "persistencia_ok": True,
        "ultimo_erro": "x",
        "ultimo_sucesso_em": None,
    }
    codigo, rotulo = saude_mod.classificar_estado(status)
    _checar("2 nunca teve sucesso -> NAO_COMPROVADO", codigo == "NAO_COMPROVADO")
    _checar("2b rotulo menciona o erro mais recente", "x" in rotulo)


def test_3_sucesso_com_novidade():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 5,
        "ultimo_sucesso_em": _ha(0.1),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar(
        "3 execucao+persistencia OK e registros_novos>0 -> SUCESSO_COM_NOVIDADE",
        codigo == "SUCESSO_COM_NOVIDADE",
    )


def test_4_sucesso_sem_novidade():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "ultimo_sucesso_em": _ha(0.1),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar(
        "4 registros_novos==0 -> SUCESSO_SEM_NOVIDADE",
        codigo == "SUCESSO_SEM_NOVIDADE",
    )


def test_5_parcial():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "parcial": True,
        "ultimo_sucesso_em": _ha(0.1),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar("5 parcial=True -> PARCIAL", codigo == "PARCIAL")


def test_5b_parcial_com_erro_mostra_o_detalhe_real():
    """Achado real (2026-10-19, Radar de quedas): sem o detalhe, uma
    falha grave (ex: cotacao indisponivel pra 10/10 tickers monitorados)
    e uma fonte de carteira so' 1h desatualizada caem na MESMA frase
    generica "algumas fontes/itens nao confirmados" - o painel deixa de
    refletir a gravidade real da execucao. Ver data/radar_quedas.py:
    processar_monitoramento, que agora preenche `erro` com o detalhe
    mesmo quando coleta_ok=True."""
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "parcial": True,
        "ultimo_erro": "Cotação indisponível para 10/10 ticker(s) monitorado(s)",
        "ultimo_sucesso_em": _ha(0.1),
    }
    codigo, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar("5b parcial com erro -> ainda PARCIAL", codigo == "PARCIAL")
    _checar("5b rotulo menciona o detalhe real do erro", "10/10" in rotulo, rotulo)


def test_5c_parcial_sem_erro_mantem_frase_generica():
    """Sem `ultimo_erro`, mantem a frase antiga - nao regride o caso ja'
    coberto pelo teste 5."""
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "parcial": True,
        "ultimo_sucesso_em": _ha(0.1),
    }
    _, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar("5c sem erro -> frase generica", "algumas fontes/itens nao confirmados" in rotulo, rotulo)


def test_6_falha_execucao_generica():
    status = {
        "execucao_ok": False,
        "persistencia_ok": True,
        "ultimo_erro": "KeyError inesperado",
        "ultimo_sucesso_em": _ha(1),
    }
    codigo, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar("6 erro sem termo de indisponibilidade -> FALHA_EXECUCAO", codigo == "FALHA_EXECUCAO")
    _checar("6b rotulo cita o erro real", "KeyError" in rotulo)


def test_7_fonte_indisponivel():
    status = {
        "execucao_ok": False,
        "persistencia_ok": True,
        "ultimo_erro": "timeout ao conectar",
        "ultimo_sucesso_em": _ha(1),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar("7 erro com 'timeout' -> FONTE_INDISPONIVEL", codigo == "FONTE_INDISPONIVEL")


def test_8_falha_persistencia():
    status = {
        "execucao_ok": True,
        "persistencia_ok": False,
        "ultimo_sucesso_em": _ha(1),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar(
        "8 execucao OK mas persistencia_ok=False -> FALHA_PERSISTENCIA",
        codigo == "FALHA_PERSISTENCIA",
    )


def test_9_dados_desatualizados():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "ultimo_sucesso_em": _ha(48),
    }
    codigo, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar("9 ultimo sucesso ha 48h com limite 6h -> DADOS_DESATUALIZADOS", codigo == "DADOS_DESATUALIZADOS")
    _checar("9b rotulo cita a idade aproximada", "48" in rotulo)


def test_10_sem_limite_de_idade_nao_marca_desatualizado():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "ultimo_sucesso_em": _ha(1000),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=None)
    _checar(
        "10 idade_maxima_horas=None nunca marca desatualizado",
        codigo == "SUCESSO_SEM_NOVIDADE",
    )


def test_11_falha_execucao_tem_prioridade_sobre_desatualizado():
    status = {
        "execucao_ok": False,
        "persistencia_ok": True,
        "ultimo_erro": "erro generico",
        "ultimo_sucesso_em": _ha(100),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar(
        "11 tentativa mais recente falhou -> reporta a falha, nao so' 'desatualizado'",
        codigo == "FALHA_EXECUCAO",
    )


def test_12_status_somente_leitura_sem_dado_e_none():
    _checar(
        "12 _status_somente_leitura(None) -> None",
        saude_mod._status_somente_leitura(None) is None,
    )


def test_13_status_somente_leitura_aceita_datetime_e_string():
    agora = datetime.now(timezone.utc)
    s1 = saude_mod._status_somente_leitura(agora)
    s2 = saude_mod._status_somente_leitura(agora.isoformat())
    _checar("13a datetime normalizado pra iso", s1["ultimo_sucesso_em"] == agora.isoformat())
    _checar("13b string aceita direto", s2["ultimo_sucesso_em"] == agora.isoformat())
    _checar("13c execucao_ok=None (desconhecido, nunca inventado)", s1["execucao_ok"] is None)


def test_14_painel_completo_cobre_todos_os_coletores_registrados():
    # Substitui o leitor de TODOS os coletores para impedir acesso a dados reais.
    registro_sem_dados = [
        {**c, "leitor": (lambda: None)}
        for c in saude_mod.REGISTRO_COLETORES
    ]

    with patch.object(saude_mod.coletores_status, "obter_status", return_value=None):
        with patch.object(saude_mod, "REGISTRO_COLETORES", registro_sem_dados):
            painel = saude_mod.obter_painel_saude()

    nomes_painel = {item["nome"] for item in painel}
    nomes_registro = {c["nome"] for c in registro_sem_dados}

    _checar(
        "14a painel tem 1 entrada por coletor registrado",
        nomes_painel == nomes_registro,
    )
    _checar(
        "14b sem nenhum dado disponivel, tudo cai em NUNCA_EXECUTADO",
        all(item["codigo_estado"] == "NUNCA_EXECUTADO" for item in painel),
    )
    _checar(
        "14c todos marcados como desconhecido (nao falso-verde)",
        all(item["desconhecido"] for item in painel),
    )


# ============================================================
# N+1 real (auditoria de performance 2026-10-24): coletores SEM leitor
# dedicado (24 de 30 em REGISTRO_COLETORES) chamavam
# coletores_status.obter_status(nome) individualmente - 24 round-trips
# sequenciais ao Supabase por carregamento de SAUDE DOS DADOS.
# obter_todos_status() (1 unica consulta, mesmo schema de linha) ja
# existia e nao era usada aqui.
# ============================================================

def test_14b_painel_usa_consulta_em_lote_nunca_uma_por_coletor():
    linhas = {c["nome"]: {"nome": c["nome"], "execucao_ok": True, "persistencia_ok": True,
                          "parcial": False, "registros_novos": 1, "ultimo_erro": None,
                          "ultimo_sucesso_em": _ha(1)}
              for c in saude_mod.REGISTRO_COLETORES if "leitor" not in c}

    with patch.object(saude_mod.coletores_status, "obter_todos_status", return_value=linhas) as m_lote, \
         patch.object(saude_mod.coletores_status, "obter_status",
                      side_effect=AssertionError("N+1: obter_status chamado por coletor, deveria usar obter_todos_status")):
        painel = saude_mod.obter_painel_saude()

    _checar("14b1 obter_todos_status chamado exatamente 1 vez (nao 1 por coletor)", m_lote.call_count == 1)
    sem_leitor = [c["nome"] for c in saude_mod.REGISTRO_COLETORES if "leitor" not in c]
    _checar(
        "14b2 coletores sem leitor dedicado recebem o status_bruto exato do lote (comportamento preservado)",
        all(next(p for p in painel if p["nome"] == nome)["status_bruto"] == linhas[nome] for nome in sem_leitor),
    )


def test_15_painel_excecao_num_leitor_nao_derruba_o_painel():
    def _leitor_que_falha():
        raise RuntimeError("Supabase fora do ar")

    registro_modificado = [dict(c) for c in saude_mod.REGISTRO_COLETORES]
    for c in registro_modificado:
        if not c["instrumentado"]:
            c["leitor"] = _leitor_que_falha

    # Achado real (2026-11-18): obter_painel_saude() busca o status dos
    # coletores SEM leitor dedicado via coletores_status.obter_todos_status()
    # (consulta em lote - ver teste 14b), nao via obter_status() (so' usado
    # pelos leitores individuais/hibridos). Mockar so' obter_status, como
    # este teste fazia antes, deixava obter_todos_status() rodar de verdade -
    # bate no Supabase real sempre que houver .streamlit/secrets.toml valido
    # na maquina (CI nunca tem esse arquivo, por isso o problema so'
    # aparecia local, nunca no CI). {} e' exatamente o que a funcao real ja
    # devolve quando o banco esta' fora do ar (data/coletores_status.py:
    # obter_todos_status - nunca lanca excecao), entao o mock abaixo
    # reproduz o MESMO degrade real, so' que deterministico em qualquer
    # maquina (com ou sem secrets.toml).
    with patch.object(
        saude_mod.coletores_status,
        "obter_status",
        side_effect=RuntimeError("banco fora do ar"),
    ):
        with patch.object(
            saude_mod.coletores_status,
            "obter_todos_status",
            return_value={},
        ) as m_lote:
            with patch.object(saude_mod, "REGISTRO_COLETORES", registro_modificado):
                painel = saude_mod.obter_painel_saude()

    _checar(
        "15 painel completo mesmo com todo leitor/obter_status lancando excecao",
        len(painel) == len(registro_modificado),
    )
    _checar(
        "15b todas as entradas ficam NUNCA_EXECUTADO (nao quebra, nao finge sucesso)",
        all(item["codigo_estado"] == "NUNCA_EXECUTADO" for item in painel),
    )
    _checar(
        "15c obter_todos_status foi de fato exercitado (nao so' os leitores dedicados)",
        m_lote.call_count >= 1,
    )


def test_16_diagnostico_infraestrutura_repassa_tabela_disponivel():
    with patch.object(saude_mod.coletores_status, "tabela_disponivel", return_value=False):
        resultado = saude_mod.diagnostico_infraestrutura()
    _checar(
        "16 diagnostico_infraestrutura repassa False (tabela ausente/erro) pra UI reagir",
        resultado is False,
    )


def test_17_toda_casa_de_research_ativa_aparece_no_painel():
    """Achado real (auditoria 2026-10-22): 'BTG Pactual Research' e 'Monte
    Bravo' sao casas ativa_por_padrao=True em data/research/__init__.py:
    CASAS (coletam de verdade, gravam research_itens com esse 'casa' - ver
    btg.py/montebravo.py:_NOME_CASA) mas nao constavam em REGISTRO_COLETORES -
    ficavam sem NENHUMA representacao neste painel (nem OK, nem falha). Este
    teste trava a lista: toda casa ativa em CASAS tem que ter uma entrada
    com o MESMO nome aqui, pra nao repetir o gap com a proxima casa nova."""
    from data.research import CASAS

    nomes_painel = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    nomes_casas_ativas = {c["nome"] for c in CASAS if c.get("ativa_por_padrao")}
    faltando = nomes_casas_ativas - nomes_painel
    _checar(
        "17 nenhuma casa ativa de research falta no painel de saude",
        not faltando,
        f"faltando: {faltando}",
    )


def test_18_btg_e_montebravo_usam_leitor_hibrido_pela_mesma_casa():
    por_nome = {c["nome"]: c for c in saude_mod.REGISTRO_COLETORES}
    for nome in ("BTG Pactual Research", "Monte Bravo"):
        _checar(f"18 {nome} esta registrado", nome in por_nome, nome)
        _checar(f"18 {nome} tem leitor hibrido proprio", "leitor" in por_nome[nome], nome)


def test_19_consumo_sem_edicao_fica_desconhecido_nao_falso_verde():
    painel = saude_mod.obter_painel_consumo(edicao=None)
    _checar(
        "19 sem edicao (banco indisponivel ou nenhuma publicada) -> CONSUMO_DESCONHECIDO pra todas as fontes",
        all(item["codigo_estado"] == "CONSUMO_DESCONHECIDO" for item in painel),
    )


def test_20_consumo_com_itens_na_secao():
    edicao = {
        "data": "2026-10-22",
        "conteudo": "\n".join([
            "2. BRASIL",
            "- Manchete A — https://a.com",
            "3. EXTERIOR",
            "- Nenhuma manchete internacional nesta coleta.",
        ]),
    }
    painel = saude_mod.obter_painel_consumo(edicao=edicao)
    por_fonte = {item["fonte"]: item for item in painel}
    _checar(
        "20a NEWS (Brasil) com 1 item -> CONSUMO_COM_ITENS",
        por_fonte["NEWS (Brasil)"]["codigo_estado"] == "CONSUMO_COM_ITENS",
    )
    _checar(
        "20b NEWS (Internacional) sem item -> CONSUMO_SEM_ITENS (nao declara coletor quebrado)",
        por_fonte["NEWS (Internacional)"]["codigo_estado"] == "CONSUMO_SEM_ITENS",
    )


def test_21_consumo_falha_na_contagem_nao_derruba_o_painel():
    edicao = {"data": "2026-10-22", "conteudo": "qualquer texto"}
    with patch("jobs.morning_call.contar_itens_por_secao", side_effect=RuntimeError("boom")):
        painel = saude_mod.obter_painel_consumo(edicao=edicao)
    _checar(
        "21 excecao na contagem -> todas as fontes com itens=0, sem lancar",
        all(item["itens"] == 0 for item in painel),
    )


def test_22_carteiras_recomendadas_tem_nome_proprio_nunca_colide_com_research():
    """Achado real (auditoria 2026-10-22): registrar_tentativa faz upsert
    por `nome` - "Genial Analisa (carteiras)"/"Safra Corretora
    (carteiras)" (jobs/radar_quedas.py) tem que ser nomes DIFERENTES de
    "Genial Analisa" (data/research/genial.py, research de verdade) e
    de "Safra Corretora" (se existir alguma outra entrada) - senao' o
    upsert de uma fonte sobrescreveria o status da outra."""
    nomes = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    _checar(
        "22a Genial Analisa (carteiras) presente",
        "Genial Analisa (carteiras)" in nomes,
    )
    _checar(
        "22b Safra Corretora (carteiras) presente",
        "Safra Corretora (carteiras)" in nomes,
    )
    _checar(
        "22c nunca existe uma entrada 'Safra Corretora' sem o sufixo (nome ambiguo)",
        "Safra Corretora" not in nomes,
    )


def test_23_mercado_cotacao_individual_presente_e_nome_diferente_do_lote():
    """Achado real (auditoria 2026-10-22): data/prices.py:obter_cotacao
    (1 ticker por vez) nunca tinha representacao no painel, so' "MERCADO"
    (data/mercado.py, cotacao EM LOTE) - caminhos de codigo diferentes,
    podem falhar isolado."""
    nomes = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    _checar("23a MERCADO (cotação individual) presente", "MERCADO (cotação individual)" in nomes)
    _checar("23b nome diferente de MERCADO (lote)", "MERCADO (cotação individual)" != "MERCADO")


def test_24_timestamp_invalido_nao_derruba_classificacao():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 1,
        "ultimo_sucesso_em": "data-invalida-vinda-do-banco",
    }
    codigo, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar(
        "24 timestamp corrompido -> NAO_COMPROVADO, nunca sucesso falso",
        codigo == "NAO_COMPROVADO",
    )
    _checar(
        "24b rotulo explica a causa sem expor excecao",
        "timestamp" in rotulo.lower() and "invalido" in rotulo.lower(),
        rotulo,
    )


def test_25_timestamp_nulo_mantem_nao_comprovado():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "ultimo_sucesso_em": None,
    }
    codigo, _ = saude_mod.classificar_estado(status)
    _checar("25 timestamp nulo continua NAO_COMPROVADO", codigo == "NAO_COMPROVADO")


# ============================================================
# Falso-positivo corrigido (investigacao 2026-11-19): coletor "sob
# demanda" de verdade (sem NENHUM job/cron autonomo - ver
# data/saude_dados.py:_COLETORES_SOB_DEMANDA_SEM_CRON) virava
# DADOS_DESATUALIZADOS so' por ninguem ter aberto a tela que o aciona
# nas ultimas horas (12-13h de silencio a noite/fim de semana e'
# esperado, nao e' falha). Testes abaixo cobrem: (a) sem cron autonomo +
# silencio -> AGUARDANDO_USO, neutro, nunca vira achado; (b) sem cron
# autonomo + tentativa recente que falhou -> continua reportando a
# falha real, nunca escondida; (c) coletor COM cron regular (sem_cron_
# autonomo=False, o default) -> comportamento 100% inalterado,
# DADOS_DESATUALIZADOS continua disparando normal.
# ============================================================

def test_26_sob_demanda_sem_cron_e_silencio_vira_aguardando_uso_neutro():
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "ultimo_sucesso_em": _ha(13),  # silencio overnight tipico, nao e' falha
    }
    codigo, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6, sem_cron_autonomo=True)
    _checar(
        "26a sob demanda sem cron + silencio -> AGUARDANDO_USO (nunca DADOS_DESATUALIZADOS)",
        codigo == "AGUARDANDO_USO",
        codigo,
    )
    _checar("26b rotulo cita a idade e explica que nao e' falha", "13" in rotulo and "nao e' falha" in rotulo, rotulo)
    _checar(
        "26c AGUARDANDO_USO nao e' alerta",
        codigo not in saude_mod._ESTADOS_ALERTA,
    )
    _checar(
        "26d AGUARDANDO_USO tambem nao e' 'desconhecido' (ha evidencia de sucesso real passado)",
        codigo not in saude_mod._ESTADOS_DESCONHECIDO,
    )


def test_27_sob_demanda_sem_cron_mas_tentativa_recente_falhou_reporta_falha_real():
    """O silencio e' esperado, mas uma FALHA recentemente registrada
    (ex: usuario abriu a tela e a coleta quebrou) nunca pode ficar
    escondida atras do novo estado neutro."""
    status = {
        "execucao_ok": False,
        "persistencia_ok": True,
        "ultimo_erro": "KeyError inesperado",
        "ultimo_sucesso_em": _ha(13),
    }
    codigo, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6, sem_cron_autonomo=True)
    _checar(
        "27a tentativa recente falhou -> FALHA_EXECUCAO, nunca AGUARDANDO_USO",
        codigo == "FALHA_EXECUCAO",
        codigo,
    )
    _checar("27b rotulo cita o erro real", "KeyError" in rotulo, rotulo)


def test_28_sob_demanda_sem_cron_fonte_indisponivel_tambem_nao_e_escondida():
    status = {
        "execucao_ok": False,
        "persistencia_ok": True,
        "ultimo_erro": "timeout ao conectar",
        "ultimo_sucesso_em": _ha(13),
    }
    codigo, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6, sem_cron_autonomo=True)
    _checar(
        "28 tentativa recente com termo de indisponibilidade -> FONTE_INDISPONIVEL, nunca escondida",
        codigo == "FONTE_INDISPONIVEL",
        codigo,
    )


def test_29_coletor_com_cron_regular_mantem_comportamento_antigo():
    """sem_cron_autonomo=False (o default, usado por MACRO/CVM/RADAR DE
    QUEDAS/etc.) nunca muda - mesmo cenario do teste 9 original."""
    status = {
        "execucao_ok": True,
        "persistencia_ok": True,
        "registros_novos": 0,
        "ultimo_sucesso_em": _ha(48),
    }
    codigo, rotulo = saude_mod.classificar_estado(status, idade_maxima_horas=6)
    _checar(
        "29a default sem_cron_autonomo=False -> DADOS_DESATUALIZADOS normal, sem regressao",
        codigo == "DADOS_DESATUALIZADOS",
        codigo,
    )
    codigo2, _ = saude_mod.classificar_estado(status, idade_maxima_horas=6, sem_cron_autonomo=False)
    _checar(
        "29b mesmo passando sem_cron_autonomo=False explicitamente -> identico",
        codigo2 == "DADOS_DESATUALIZADOS",
        codigo2,
    )


def test_30_painel_aplica_sem_cron_autonomo_so_pros_coletores_da_lista():
    """Teste de integracao via obter_painel_saude: injeta o MESMO status
    (sucesso ha' 2000h - maior que QUALQUER idade_maxima_horas usado no
    registro, garantindo "desatualizado" pra todo mundo) pra TODOS os
    coletores sem leitor dedicado - so' os que estao em
    _COLETORES_SOB_DEMANDA_SEM_CRON devem virar AGUARDANDO_USO; os demais
    (MACRO/CVM/RADAR DE QUEDAS/etc., cron regular) continuam
    DADOS_DESATUALIZADOS como antes (prova de regressao zero)."""
    idade_maxima_usada = max(
        c.get("idade_maxima_horas", 0) for c in saude_mod.REGISTRO_COLETORES if "leitor" not in c
    )
    linhas = {
        c["nome"]: {
            "execucao_ok": True, "persistencia_ok": True, "parcial": False,
            "registros_novos": 0, "ultimo_erro": None,
            "ultimo_sucesso_em": _ha(idade_maxima_usada + 100),
        }
        for c in saude_mod.REGISTRO_COLETORES if "leitor" not in c
    }
    with patch.object(saude_mod.coletores_status, "obter_todos_status", return_value=linhas):
        painel = saude_mod.obter_painel_saude()

    por_nome = {item["nome"]: item for item in painel}
    for nome in saude_mod._COLETORES_SOB_DEMANDA_SEM_CRON:
        _checar(
            f"30a {nome} (sob demanda sem cron) -> AGUARDANDO_USO",
            por_nome[nome]["codigo_estado"] == "AGUARDANDO_USO",
            por_nome[nome]["codigo_estado"],
        )
        _checar(f"30b {nome} nunca marcado como alerta", not por_nome[nome]["alerta"])

    coletores_com_cron = [
        c["nome"] for c in saude_mod.REGISTRO_COLETORES
        if "leitor" not in c and c["nome"] not in saude_mod._COLETORES_SOB_DEMANDA_SEM_CRON
    ]
    _checar("30c ha pelo menos 1 coletor com cron regular pra comparar", bool(coletores_com_cron))
    for nome in coletores_com_cron:
        _checar(
            f"30d {nome} (cron regular, sem mudanca) -> continua DADOS_DESATUALIZADOS",
            por_nome[nome]["codigo_estado"] == "DADOS_DESATUALIZADOS",
            por_nome[nome]["codigo_estado"],
        )


def _nomes_registrados_por_macro():
    """Nomes de coletor que data/macro.py passa pro 1o argumento de
    registrar_tentativa, lidos da AST (nao por import/execucao - nada de
    rede). So' literais: as chamadas com variavel (`nome_coletor`, em
    obter_cenario_global) usam nomes ja' cobertos por outras entradas e
    nao dao pra resolver estaticamente."""
    import ast

    caminho = Path(__file__).parent.parent / "data" / "macro.py"
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    nomes = set()
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        chamado = getattr(no.func, "id", None) or getattr(no.func, "attr", None)
        if chamado != "registrar_tentativa" or not no.args:
            continue
        primeiro = no.args[0]
        if isinstance(primeiro, ast.Constant) and isinstance(primeiro.value, str):
            nomes.add(primeiro.value)
    return nomes


def test_31_todo_coletor_de_macro_que_registra_tentativa_aparece_no_painel():
    """Bug real (auditoria completa 2026-11-26, achado na revisao da PR
    #369): data/macro.py:obter_selic_meta_copom passou a chamar
    registrar_tentativa("MACRO (BCB - Selic Copom)", ...) mas a entrada
    nunca foi adicionada em REGISTRO_COLETORES - e obter_painel_saude()
    itera ESTE registro, nunca a tabela coletores_status. Resultado: o
    coletor gravava status e continuava 100% invisivel no painel, ou seja,
    a instrumentacao nao resolvia nada na pratica.

    Mesma ideia do test_17 (casas de research): derivar a lista esperada
    da FONTE DE VERDADE - aqui, as chamadas reais de registrar_tentativa
    em data/macro.py - em vez de repetir nomes a mao. Generaliza o
    achado: qualquer linha de Saude nova que data/macro.py registrar sem
    entrada no inventario quebra este teste."""
    registrados_no_codigo = _nomes_registrados_por_macro()
    _checar(
        "31a a leitura da AST achou as chamadas de registrar_tentativa em data/macro.py",
        len(registrados_no_codigo) >= 5,
        f"(achou {sorted(registrados_no_codigo)})",
    )
    nomes_painel = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    faltando = registrados_no_codigo - nomes_painel
    _checar(
        "31b nenhum coletor de data/macro.py falta no inventario do painel",
        not faltando,
        f"faltando: {sorted(faltando)}",
    )
    _checar(
        "31c especificamente 'MACRO (BCB - Selic Copom)' (plano B da Selic) esta registrado",
        "MACRO (BCB - Selic Copom)" in nomes_painel,
    )


def test_32_linha_do_copom_e_separada_da_do_sgs_e_aparece_no_painel_montado():
    """A linha do Copom (www.bcb.gov.br) nunca pode ser a mesma do SGS
    (api.bcb.gov.br): registrar_tentativa faz upsert por `nome`, nome
    igual faria uma sobrescrever o status da outra - e o Copom importa
    justamente quando o SGS esta' quebrado. Aqui confirmamos as 2 linhas
    distintas E que a nova de fato sai em obter_painel_saude()."""
    por_nome = {c["nome"]: c for c in saude_mod.REGISTRO_COLETORES}
    copom = por_nome.get("MACRO (BCB - Selic Copom)")
    sgs = por_nome.get("MACRO (BCB - Selic)")
    _checar("32a as 2 linhas existem e sao entradas distintas", copom is not None and sgs is not None)
    _checar("32b fontes diferentes (nunca a mesma string de fonte)", copom["fonte"] != sgs["fonte"])
    _checar("32c categoria Macro e instrumentado=True", copom["categoria"] == "Macro" and copom["instrumentado"] is True)

    status_copom = {
        "execucao_ok": True, "persistencia_ok": True, "parcial": False,
        "registros_novos": 1, "ultimo_erro": None, "ultimo_sucesso_em": _ha(1),
    }
    with patch.object(saude_mod.coletores_status, "obter_todos_status",
                      return_value={"MACRO (BCB - Selic Copom)": status_copom}):
        painel = saude_mod.obter_painel_saude()
    linha = next((item for item in painel if item["nome"] == "MACRO (BCB - Selic Copom)"), None)
    _checar("32d a linha sai no painel montado (antes do fix nao saia de jeito nenhum)", linha is not None)
    _checar(
        "32e com tentativa recente de sucesso, o estado reflete o sucesso (nao AGUARDANDO_USO)",
        linha["codigo_estado"].startswith("SUCESSO"),
        linha["codigo_estado"],
    )


def test_33_falha_real_do_copom_aparece_como_alerta_mesmo_sendo_sob_demanda():
    """Estar em _COLETORES_SOB_DEMANDA_SEM_CRON so' impede o falso-positivo
    do SILENCIO (ver test_30) - uma falha REAL continua alertando, que e'
    todo o motivo da instrumentacao existir."""
    status_falha = {
        "execucao_ok": False, "persistencia_ok": True, "parcial": False,
        "registros_novos": 0, "ultimo_erro": "Timeout: site do BC fora",
        "ultimo_sucesso_em": _ha(40), "ultima_tentativa_em": _ha(1),
    }
    with patch.object(saude_mod.coletores_status, "obter_todos_status",
                      return_value={"MACRO (BCB - Selic Copom)": status_falha}):
        painel = saude_mod.obter_painel_saude()
    linha = next(item for item in painel if item["nome"] == "MACRO (BCB - Selic Copom)")
    # o estado exato depende do texto do erro (aqui "Timeout" cai em
    # FONTE_INDISPONIVEL, ver _TERMOS_INDISPONIBILIDADE) - o que este
    # teste trava e' que a falha ALERTA, nunca vira AGUARDANDO_USO.
    _checar(
        "33a falha de execucao do Copom e' alerta de verdade (nunca mascarada por 'sob demanda')",
        linha["alerta"] is True and linha["codigo_estado"] in saude_mod._ESTADOS_ALERTA,
        f"({linha['codigo_estado']}, alerta={linha['alerta']})",
    )
    _checar(
        "33b nunca classificada como silencio esperado quando houve falha real",
        linha["codigo_estado"] != "AGUARDANDO_USO",
        linha["codigo_estado"],
    )


def _nomes_registrados_por_ast(caminho_relativo):
    """Generaliza `_nomes_registrados_por_macro` (test_31) pra qualquer
    arquivo-fonte: le' via AST (nunca import/execucao, nada de rede) os
    nomes passados ao 1o argumento de toda chamada a `registrar_tentativa`
    nele. Resolve 2 formas: literal direto (`registrar_tentativa("X", ...)`,
    usado em data/macro.py etc.) e o padrao `_NOME_COLETOR = "X"` no
    escopo do modulo + `registrar_tentativa(_NOME_COLETOR, ...)` (usado em
    todo data/earnings/*.py - cvm_dre.py/cvm_dfc.py/cvm_balanco.py/
    sec_xbrl.py/reviewer.py). Qualquer coisa mais dinamica que isso (ex:
    variavel vinda de parametro de funcao, loop sobre uma lista de casas -
    ver data/research/__init__.py:coletar_casa) nao da pra resolver
    estaticamente - mesma limitacao documentada desde a 1a versao."""
    import ast

    caminho = Path(__file__).parent.parent / caminho_relativo
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))

    constantes_modulo = {}
    for no in arvore.body:
        if isinstance(no, ast.Assign) and len(no.targets) == 1 and isinstance(no.targets[0], ast.Name):
            valor = no.value
            if isinstance(valor, ast.Constant) and isinstance(valor.value, str):
                constantes_modulo[no.targets[0].id] = valor.value

    nomes = set()
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        chamado = getattr(no.func, "id", None) or getattr(no.func, "attr", None)
        if chamado != "registrar_tentativa" or not no.args:
            continue
        primeiro = no.args[0]
        if isinstance(primeiro, ast.Constant) and isinstance(primeiro.value, str):
            nomes.add(primeiro.value)
        elif isinstance(primeiro, ast.Name) and primeiro.id in constantes_modulo:
            nomes.add(constantes_modulo[primeiro.id])
    return nomes


def test_34_todo_coletor_de_coletor_local_que_registra_tentativa_aparece_no_painel():
    """Mesma classe de bug do test_31 (auditoria 2026-11-26, varredura
    completa de todos os nomes literais passados a registrar_tentativa
    em data/**, jobs/*.py e coletor_local.py contra REGISTRO_COLETORES),
    achada num 2o arquivo: coletor_local.py:main ja' chamava
    registrar_tentativa("NEWS (resumos)", ...) desde a reformulacao
    editorial do Market News (PR #29) - bem antes da instrumentacao do
    Selic Copom - mas a entrada nunca foi adicionada aqui. Mesma ideia:
    derivar a lista esperada da FONTE DE VERDADE (as chamadas reais em
    coletor_local.py) em vez de repetir nomes a mao - generaliza a
    protecao pra qualquer nome novo que este arquivo passar a registrar."""
    registrados_no_codigo = _nomes_registrados_por_ast("coletor_local.py")
    _checar(
        "34a a leitura da AST achou as chamadas de registrar_tentativa em coletor_local.py",
        len(registrados_no_codigo) >= 2,
        f"(achou {sorted(registrados_no_codigo)})",
    )
    nomes_painel = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    faltando = registrados_no_codigo - nomes_painel
    _checar(
        "34b nenhum coletor de coletor_local.py falta no inventario do painel",
        not faltando,
        f"faltando: {sorted(faltando)}",
    )
    _checar(
        "34c especificamente 'NEWS (resumos)' (pre-geracao de resumos de IA) esta registrado",
        "NEWS (resumos)" in nomes_painel,
    )


def test_35_todo_coletor_de_x_radar_que_registra_tentativa_aparece_no_painel():
    """Mesma classe de bug do test_31/test_34, achada num 3o arquivo:
    data/x_radar/__init__.py:executar_ciclo ja' chama registrar_tentativa
    ("X Radar (Inteligência Social)", ...) em 3 pontos (sem credencial,
    sucesso e excecao - ver PR #202) desde 2026-10-30, mas a entrada nunca
    foi adicionada aqui. Mesma ideia de derivar da FONTE DE VERDADE."""
    registrados_no_codigo = _nomes_registrados_por_ast("data/x_radar/__init__.py")
    _checar(
        "35a a leitura da AST achou as chamadas de registrar_tentativa em data/x_radar/__init__.py",
        len(registrados_no_codigo) >= 1,
        f"(achou {sorted(registrados_no_codigo)})",
    )
    nomes_painel = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    faltando = registrados_no_codigo - nomes_painel
    _checar(
        "35b nenhum coletor de data/x_radar/__init__.py falta no inventario do painel",
        not faltando,
        f"faltando: {sorted(faltando)}",
    )
    _checar(
        "35c especificamente 'X Radar (Inteligência Social)' esta registrado",
        "X Radar (Inteligência Social)" in nomes_painel,
    )


def test_36_cvm_fluxo_de_caixa_trimestral_aparece_no_painel():
    """Mesma classe de bug do test_31/34/35, achada na auditoria
    coletores/saude-dados 2026-12-01 (Fase A): data/earnings/cvm_dfc.py
    ja' chama registrar_tentativa("CVM (Fluxo de Caixa trimestral)", ...)
    desde a feature de 2026-11-02 (commit 731cf1b), mas a entrada nunca
    tinha sido adicionada em REGISTRO_COLETORES - a 7a instancia deste
    padrao de gap no projeto. Mesma ideia de derivar da FONTE DE VERDADE
    (a chamada real no arquivo) em vez de so' conferir o nome a mao."""
    registrados_no_codigo = _nomes_registrados_por_ast("data/earnings/cvm_dfc.py")
    _checar(
        "36a a leitura da AST achou a chamada de registrar_tentativa em data/earnings/cvm_dfc.py",
        len(registrados_no_codigo) >= 1,
        f"(achou {sorted(registrados_no_codigo)})",
    )
    nomes_painel = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    faltando = registrados_no_codigo - nomes_painel
    _checar(
        "36b nenhum coletor de data/earnings/cvm_dfc.py falta no inventario do painel",
        not faltando,
        f"faltando: {sorted(faltando)}",
    )
    _checar(
        "36c especificamente 'CVM (Fluxo de Caixa trimestral)' esta registrado",
        "CVM (Fluxo de Caixa trimestral)" in nomes_painel,
    )


def test_37_cvm_balanco_trimestral_aparece_no_painel():
    """Mesmo gap do test_36, achado no mesmo arquivo-fonte da auditoria
    2026-12-01: data/earnings/cvm_balanco.py ja' chama registrar_tentativa
    ("CVM (Balanco trimestral)", ...) desde a mesma feature de
    2026-11-02, tambem sem entrada correspondente em REGISTRO_COLETORES."""
    registrados_no_codigo = _nomes_registrados_por_ast("data/earnings/cvm_balanco.py")
    _checar(
        "37a a leitura da AST achou a chamada de registrar_tentativa em data/earnings/cvm_balanco.py",
        len(registrados_no_codigo) >= 1,
        f"(achou {sorted(registrados_no_codigo)})",
    )
    nomes_painel = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    faltando = registrados_no_codigo - nomes_painel
    _checar(
        "37b nenhum coletor de data/earnings/cvm_balanco.py falta no inventario do painel",
        not faltando,
        f"faltando: {sorted(faltando)}",
    )
    _checar(
        "37c especificamente 'CVM (Balanco trimestral)' esta registrado",
        "CVM (Balanco trimestral)" in nomes_painel,
    )


def test_38_equity_fundamentos_anuais_aparece_no_painel():
    """Mesma classe de bug do test_31/34/35/36/37, achada de novo na
    auditoria de 2026-12-11 (docs/auditoria-valuation-institucional-
    setores-qualidade-20261211.md, achado 14 - '8a recorrencia'):
    data/prices.py:_fundamentos_anuais_com_retry ja' chama
    registrar_tentativa(_NOME_COLETOR_FUNDAMENTOS_ANUAIS, ...) desde
    2026-12-04, mas a entrada nunca tinha sido adicionada em
    REGISTRO_COLETORES - o coletor que alimenta EBIT/receita/Total
    Assets/FCO (obter_fundamentos_avancados) e Net Income/Cash
    Dividends Paid (obter_payout_calculado, fallback real de payout do
    Valuation) ficava invisivel nesta aba."""
    registrados_no_codigo = _nomes_registrados_por_ast("data/prices.py")
    _checar(
        "38a a leitura da AST achou chamadas de registrar_tentativa em data/prices.py",
        len(registrados_no_codigo) >= 2,
        f"(achou {sorted(registrados_no_codigo)})",
    )
    nomes_painel = {c["nome"] for c in saude_mod.REGISTRO_COLETORES}
    faltando = registrados_no_codigo - nomes_painel
    _checar(
        "38b nenhum coletor de data/prices.py falta no inventario do painel",
        not faltando,
        f"faltando: {sorted(faltando)}",
    )
    _checar(
        "38c especificamente 'EQUITY (Fundamentos anuais)' esta registrado",
        "EQUITY (Fundamentos anuais)" in nomes_painel,
    )
    _checar(
        "38d esta' tambem marcado sem cron autonomo (so' sob acao do usuario - Visao 360/Excel/Comite)",
        "EQUITY (Fundamentos anuais)" in saude_mod._COLETORES_SOB_DEMANDA_SEM_CRON,
    )


def test_39_resumo_qualidade_fundamentos_sem_universo_quando_supabase_fora_do_ar():
    """uniao_watchlists_todos_usuarios()=None (Supabase fora do ar) nunca
    deve virar 'nenhum ticker monitorado' nem travar o resumo - mesma
    distincao de None vs [] documentada em
    _tickers_monitorados_fundamentos_anuais/data.user_prefs."""
    with patch("data.user_prefs.uniao_watchlists_todos_usuarios", return_value=None):
        resumo = saude_mod.resumo_qualidade_fundamentos_anuais()
    _checar("39a tickers_sem_universo=True", resumo["tickers_sem_universo"] is True)
    _checar("39b tickers_testados vazio", resumo["tickers_testados"] == [])
    _checar(
        "39c por_campo cobre os 7 campos, todos zerados",
        all(
            resumo["por_campo"][c] == {"ausente": 0, "nome_alternativo": 0, "primario": 0}
            for c in saude_mod._CAMPOS_FUNDAMENTOS_ANUAIS
        ),
    )


def test_40_resumo_qualidade_fundamentos_agrega_campos_ausentes_e_nomes_alternativos():
    """Nucleo da secao 2.1.2 (achados 13/14 da auditoria 2026-12-11):
    agrega, pra uma lista REAL de tickers, quantos ficaram sem cada um
    dos 7 campos (ex: EBIT ausente em banco por guard de setor) e
    quantos usaram um NOME DE LINHA ALTERNATIVO (PR #445) em vez do
    primario - nunca recalcula o fallback aqui, so' LE o que
    data/prices.py ja' calculou (_nomes_linha_usados/nomes_linha_usados)."""
    def _fake_avancados(ticker):
        if ticker == "BANCO4":
            return {"_nomes_linha_usados": {
                "ebit": None, "interest_expense": None, "receita": "Operating Revenue",
                "total_assets": "Total Assets", "fco": "Operating Cash Flow",
            }}
        return {"_nomes_linha_usados": {
            "ebit": "EBIT", "interest_expense": "Interest Expense Non Operating",
            "receita": "Operating Revenue", "total_assets": "Total Assets",
            "fco": "Operating Cash Flow",
        }}

    def _fake_payout(ticker):
        return {"nomes_linha_usados": {"net_income": "Net Income", "dividendos_pagos": "Cash Dividends Paid"}}

    def _fake_indicadores(ticker):
        return {"moeda_fonte": "BRL"}

    with patch("data.prices.obter_fundamentos_avancados", side_effect=_fake_avancados), \
         patch("data.prices.obter_payout_calculado", side_effect=_fake_payout), \
         patch("data.prices.obter_indicadores", side_effect=_fake_indicadores):
        resumo = saude_mod.resumo_qualidade_fundamentos_anuais(tickers=["PETR4", "BANCO4"])

    _checar("40a tickers_sem_universo=False", resumo["tickers_sem_universo"] is False)
    _checar("40b nenhum ticker totalmente sem dado", resumo["tickers_sem_nenhum_dado"] == [])
    _checar(
        "40c EBIT ausente pra 1 dos 2 (BANCO4, guard de setor financeiro)",
        resumo["por_campo"]["ebit"] == {"ausente": 1, "nome_alternativo": 0, "primario": 1},
    )
    _checar(
        "40d Interest Expense usou nome ALTERNATIVO pra PETR4 ('Interest Expense Non Operating' != primario 'Interest Expense')",
        resumo["por_campo"]["interest_expense"] == {"ausente": 1, "nome_alternativo": 1, "primario": 0},
    )
    _checar(
        "40e receita/total_assets/fco vieram primarios pros 2 tickers",
        all(
            resumo["por_campo"][c] == {"ausente": 0, "nome_alternativo": 0, "primario": 2}
            for c in ("receita", "total_assets", "fco")
        ),
    )
    _checar(
        "40f net_income/dividendos_pagos (via obter_payout_calculado) vieram primarios pros 2 tickers",
        all(
            resumo["por_campo"][c] == {"ausente": 0, "nome_alternativo": 0, "primario": 2}
            for c in ("net_income", "dividendos_pagos")
        ),
    )
    _checar("40g moeda reportada (nao recalculada) pros 2 tickers", resumo["moedas"] == {"PETR4": "BRL", "BANCO4": "BRL"})


def test_41_resumo_qualidade_fundamentos_ticker_com_falha_total_nunca_derruba_o_resumo():
    """Uma excecao real (rede) ao consultar 1 ticker especifico so' marca
    ESSE ticker como totalmente sem dado (7 campos ausentes) - nunca
    lanca excecao nem derruba o resumo inteiro (mesmo espirito de
    obter_painel_saude)."""
    with patch("data.prices.obter_fundamentos_avancados", side_effect=Exception("rede fora do ar")), \
         patch("data.prices.obter_payout_calculado", side_effect=Exception("rede fora do ar")), \
         patch("data.prices.obter_indicadores", side_effect=Exception("rede fora do ar")):
        resumo = saude_mod.resumo_qualidade_fundamentos_anuais(tickers=["XPTO9"])
    _checar("41a nao lanca excecao e retorna resumo normal", isinstance(resumo, dict))
    _checar("41b XPTO9 marcado como totalmente sem dado", resumo["tickers_sem_nenhum_dado"] == ["XPTO9"])
    _checar(
        "41c todos os 7 campos contam XPTO9 como ausente",
        all(resumo["por_campo"][c]["ausente"] == 1 for c in saude_mod._CAMPOS_FUNDAMENTOS_ANUAIS),
    )
    _checar("41d moeda de XPTO9 e' None (falha ao consultar)", resumo["moedas"]["XPTO9"] is None)


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            try:
                fn()
            except AssertionError:
                pass

    print()
    if _FALHAS:
        print(f"FALHARAM {len(_FALHAS)}: {_FALHAS}")
        sys.exit(1)
    print("TODOS OS TESTES DE SAUDE DOS DADOS PASSARAM")
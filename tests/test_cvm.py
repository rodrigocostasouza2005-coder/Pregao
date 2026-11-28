# -*- coding: utf-8 -*-
"""Testes de data/cvm.py (ate 2026-10-08 esse modulo nao tinha NENHUM
teste automatizado, apesar de ser a fonte usada por CVM/CALENDARIO/
EQUITY). Cobre 2 achados reais desta sessao:

1. obter_documentos_cvm NUNCA chama _documentos_brutos (nem bate na
   fonte) quando o ticker nao tem CNPJ mapeado - so' confere a curto-
   circuito, sem rede real (mocka obter_cnpj/_mapa_ticker_cnpj).
2. data_referencia vindo do CSV da CVM as vezes chega como float('nan')
   (campo vazio, lido pelo pandas) - precisa virar None (nunca "nan"
   literal na UI, bug real corrigido em data/cvm.py:obter_documentos_cvm).

Mocka _documentos_brutos/_mapa_ticker_cnpj diretamente - nunca faz
chamada de rede. Uso: python tests/test_cvm.py (venv do projeto)."""
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import data.cvm as cvm_mod

_FALHAS = []


def _checar(nome, condicao, detalhe=""):
    status = "OK" if condicao else "FALHOU"
    print(f"[{status}] {nome} {detalhe}")
    if not condicao:
        _FALHAS.append(nome)
        # 2026-10-10: faz a checagem REALMENTE falhar sob pytest (antes so'
        # imprimia e guardava em _FALHAS, lido so' pelo runner `__main__` -
        # sob pytest toda funcao test_* passava mesmo com condicao=False,
        # a menos que outra linha lancasse excecao por acidente; ver
        # investigacao registrada no relatorio da auditoria 2026-10-10)
        raise AssertionError(f"{nome} {detalhe}".strip())


def _limpar_cache():
    # obter_documentos_cvm/obter_documentos_watchlist sao @st.cache_data
    # (2026-10-08) - limpa entre testes pra cada mock valer de verdade,
    # nunca reaproveitar resultado de uma chamada anterior do MESMO
    # processo de teste.
    cvm_mod.obter_documentos_cvm.clear()
    cvm_mod.obter_documentos_watchlist.clear()


def test_1_sem_cnpj_mapeado_nao_busca_documentos_brutos():
    _limpar_cache()
    chamadas = []
    with patch.object(cvm_mod, "obter_cnpj", return_value=None), \
         patch.object(cvm_mod, "_documentos_brutos", side_effect=lambda cnpj: chamadas.append(cnpj) or []):
        resultado = cvm_mod.obter_documentos_cvm("MELI34")
    _checar("1a ticker sem CNPJ mapeado -> [] (nunca None - fonte respondeu, so' nao ha' nada pra esse ticker)",
             resultado == [])
    _checar("1b _documentos_brutos NUNCA e' chamado (curto-circuito antes de bater na fonte)",
             chamadas == [], f"(chamadas={chamadas})")


def test_2_com_cnpj_mapeado_busca_documentos_brutos_normalmente():
    _limpar_cache()
    with patch.object(cvm_mod, "obter_cnpj", return_value="11.222.333/0001-44"), \
         patch.object(cvm_mod, "_documentos_brutos", return_value=[]):
        resultado = cvm_mod.obter_documentos_cvm("PETR4")
    _checar("2 ticker com CNPJ mapeado mas sem documento nenhum -> [] (fonte respondeu, lista vazia de verdade)",
             resultado == [])


def test_3_fonte_indisponivel_retorna_none_nao_lista_vazia():
    _limpar_cache()
    with patch.object(cvm_mod, "obter_cnpj", return_value="11.222.333/0001-44"), \
         patch.object(cvm_mod, "_documentos_brutos", return_value=None):
        resultado = cvm_mod.obter_documentos_cvm("PETR4")
    _checar("3 fonte de verdade fora do ar -> None (distinto de [] - nunca confunde 'sem CNPJ' com 'fonte caiu')",
             resultado is None)


def _linha_bruta(data_entrega="2026-09-15", data_referencia=None, categoria="Fato Relevante", tipo=None):
    linha = {
        "Categoria": categoria, "Tipo": tipo, "Assunto": "Comunicado de teste",
        "Data_Entrega": data_entrega, "Data_Referencia": data_referencia,
        "Link_Download": "https://cvm.example/doc.pdf",
    }
    return linha


def test_4_data_referencia_nan_vira_none_nunca_aparece_como_texto():
    # pandas le campo vazio do CSV como float('nan') - bool(nan) e' True
    # em Python, entao "if d.get('data_referencia')" NAO filtra isso;
    # sem _limpar_texto, a UI mostrava "(ref. nan)" literalmente
    # (achado real, ver ui/calendario_tab.py:_render_contexto_historico).
    _limpar_cache()
    bruta = _linha_bruta(data_referencia=float("nan"))
    with patch.object(cvm_mod, "obter_cnpj", return_value="11.222.333/0001-44"), \
         patch.object(cvm_mod, "_documentos_brutos", return_value=[bruta]):
        resultado = cvm_mod.obter_documentos_cvm("PETR4")
    _checar("4a documento foi retornado", len(resultado) == 1)
    _checar("4b data_referencia NaN virou None (nunca a string 'nan')",
             resultado[0]["data_referencia"] is None, f"(valor={resultado[0]['data_referencia']!r})")


def test_5_data_referencia_valida_passa_intacta():
    _limpar_cache()
    bruta = _linha_bruta(data_referencia="2026-06-30")
    with patch.object(cvm_mod, "obter_cnpj", return_value="11.222.333/0001-44"), \
         patch.object(cvm_mod, "_documentos_brutos", return_value=[bruta]):
        resultado = cvm_mod.obter_documentos_cvm("PETR4")
    _checar("5 data_referencia valida (string ISO) passa intacta, sem ser descartada por engano",
             resultado[0]["data_referencia"] == "2026-06-30", f"(valor={resultado[0]['data_referencia']!r})")


def test_6_data_referencia_none_continua_none():
    _limpar_cache()
    bruta = _linha_bruta(data_referencia=None)
    with patch.object(cvm_mod, "obter_cnpj", return_value="11.222.333/0001-44"), \
         patch.object(cvm_mod, "_documentos_brutos", return_value=[bruta]):
        resultado = cvm_mod.obter_documentos_cvm("PETR4")
    _checar("6 data_referencia ausente (None) continua None (nunca virou 'None' string)",
             resultado[0]["data_referencia"] is None)


def test_7_watchlist_so_salva_quando_ha_documento():
    _limpar_cache()
    salvou = []
    with patch.object(cvm_mod, "obter_cnpj", return_value=None), \
         patch.object(cvm_mod, "_documentos_brutos", return_value=[]), \
         patch.object(cvm_mod, "salvar_documentos", side_effect=lambda docs: salvou.append(docs) or (True, None)):
        documentos, falhas = cvm_mod.obter_documentos_watchlist(["MELI34"])
    _checar("7a nenhum documento (sem CNPJ) -> lista vazia, sem falha reportada (fonte respondeu)",
             documentos == [] and falhas == [])
    _checar("7b salvar_documentos nunca e' chamado quando nao ha' nenhum documento",
             salvou == [])


def test_8_mesmo_documento_em_2_tickers_do_mesmo_emissor_mantem_os_2_tickers():
    """Bug real corrigido (auditoria 2026-10-10): watchlist com 2 tickers
    do mesmo emissor (ex: PETR3+PETR4) - obter_documentos_cvm retorna o
    MESMO Fato Relevante (mesmo link) pra cada um, so' com 'ticker'
    diferente. Antes da correcao, salvar_documentos criava 1 item por
    ticker (tickers=[ticker]) e store.salvar_itens deduplicava por link
    mantendo so' a ULTIMA ocorrencia - o outro ticker era perdido."""
    itens_salvos = []
    with patch.object(cvm_mod.store, "salvar_itens", side_effect=lambda itens: itens_salvos.append(itens) or (True, None)):
        ok, _falha = cvm_mod.salvar_documentos([
            {"ticker": "PETR3", "assunto": "Fato Relevante - Acordo X", "data": "2026-10-01",
             "tipo": "FATO_RELEVANTE", "link": "https://cvm/doc/123"},
            {"ticker": "PETR4", "assunto": "Fato Relevante - Acordo X", "data": "2026-10-01",
             "tipo": "FATO_RELEVANTE", "link": "https://cvm/doc/123"},
        ])
    _checar("8a salvar_documentos retorna True", ok is True)
    _checar("8b chamou store.salvar_itens exatamente 1x", len(itens_salvos) == 1, f"(itens_salvos={itens_salvos})")
    itens = itens_salvos[0]
    _checar("8c so' 1 item persistido pro link duplicado (nao 2 linhas pro mesmo documento)",
             len(itens) == 1, f"(itens={itens})")
    _checar("8d o item final tem OS 2 tickers (PETR3 e PETR4), nenhum perdido",
             sorted(itens[0]["tickers"]) == ["PETR3", "PETR4"], f"(tickers={itens[0]['tickers']})")


def test_9_documentos_de_links_diferentes_continuam_itens_separados():
    itens_salvos = []
    with patch.object(cvm_mod.store, "salvar_itens", side_effect=lambda itens: itens_salvos.append(itens) or (True, None)):
        cvm_mod.salvar_documentos([
            {"ticker": "PETR4", "assunto": "Fato Relevante A", "data": "2026-10-01",
             "tipo": "FATO_RELEVANTE", "link": "https://cvm/doc/1"},
            {"ticker": "VALE3", "assunto": "Fato Relevante B", "data": "2026-10-02",
             "tipo": "FATO_RELEVANTE", "link": "https://cvm/doc/2"},
        ])
    itens = itens_salvos[0]
    _checar("9 links diferentes continuam 2 itens separados (nao agrupa indevidamente)", len(itens) == 2, f"(itens={itens})")


def _limpar_cache_fca_ipe():
    cvm_mod._mapa_ticker_cnpj.clear()
    cvm_mod._ultimo_mapa_ticker_valido.clear()
    cvm_mod._ipe_ano.clear()
    cvm_mod._ultimo_ipe_valido_por_ano.clear()


def test_10_fca_sucesso_registra_tentativa_e_atualiza_cache_de_fallback():
    _limpar_cache_fca_ipe()
    import pandas as pd

    df_fca = pd.DataFrame({"Codigo_Negociacao": ["PETR4"], "CNPJ_Companhia": ["33.000.167/0001-01"]})
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_fca), \
         patch.object(cvm_mod, "registrar_tentativa") as mock_reg:
        mapa = cvm_mod._mapa_ticker_cnpj()
    _checar("10a mapa tem o ticker esperado", mapa.get("PETR4") == "33.000.167/0001-01", f"(mapa={mapa})")
    _checar("10b registra CVM (FCA) execucao_ok=True",
            mock_reg.call_args.args[0] == "CVM (FCA)" and mock_reg.call_args.kwargs.get("execucao_ok") is True,
            f"(call={mock_reg.call_args})")
    _checar("10c cache de fallback foi atualizado", cvm_mod._ultimo_mapa_ticker_valido() == mapa)


def test_11_fca_falha_apos_sucesso_reaproveita_ultimo_mapa_valido():
    """Bug real corrigido (auditoria missao coletores, 2026-10-13): mesma
    classe de bug ja corrigida em MERCADO/B3 (9d765e9) - uma falha
    TRANSITORIA do FCA bem no momento em que o cache_data de 24h expira
    nao pode mais travar obter_cnpj em {} (-> None pra TODO ticker) por
    24h inteiras; deve reaproveitar o ultimo mapa bom."""
    _limpar_cache_fca_ipe()
    import pandas as pd

    df_fca = pd.DataFrame({"Codigo_Negociacao": ["VALE3"], "CNPJ_Companhia": ["33.592.510/0001-54"]})
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_fca), \
         patch.object(cvm_mod, "registrar_tentativa"):
        primeiro = cvm_mod._mapa_ticker_cnpj()

    cvm_mod._mapa_ticker_cnpj.clear()  # simula o TTL de 24h expirando
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=None), \
         patch.object(cvm_mod, "registrar_tentativa") as mock_reg:
        segundo = cvm_mod._mapa_ticker_cnpj()

    _checar("11a primeira chamada (sucesso) tem VALE3", "VALE3" in primeiro, f"(primeiro={primeiro})")
    _checar("11b falha transitoria NAO retorna {} - reaproveita o mapa bom anterior",
            segundo == primeiro, f"(segundo={segundo}, primeiro={primeiro})")
    _checar("11c mesmo reaproveitando dado antigo, registra execucao_ok=False (tentativa falhou de verdade)",
            mock_reg.call_args.kwargs.get("execucao_ok") is False, f"(call={mock_reg.call_args})")


def test_11b_tickers_com_cnpj_cvm_filtra_linha_malformada_do_fca():
    """Reforma estrutural do CALENDARIO (2026-10-24): tickers_com_cnpj_cvm
    e' o universo real de acoes/units pra coleta de datas de resultado -
    achado real da auditoria (2026-10-23): o dump do FCA tem pelo menos 1
    linha malformada ("NAO HA" no lugar do codigo de negociacao), que
    nunca pode entrar no universo como ticker fantasma."""
    _limpar_cache_fca_ipe()
    import pandas as pd

    df_fca = pd.DataFrame({
        "Codigo_Negociacao": ["PETR4", "BPAC11", "B3SA3", "NÃO HÁ", "xyz", "wege3", "0", "00000"],
        "CNPJ_Companhia": ["33.000.167/0001-01", "11.111.111/0001-11", "09.346.601/0001-25",
                            "00.249.786/0001-85", "22.222.222/0001-22", "90.442.980/0001-37",
                            "11.111.111/0001-99", "22.222.222/0001-88"],
    })
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_fca), \
         patch.object(cvm_mod, "registrar_tentativa"):
        universo = cvm_mod.tickers_com_cnpj_cvm()
    _checar("11b.1 tickers validos (4+2 digitos) presentes", {"PETR4", "BPAC11"} <= universo, f"(universo={universo})")
    _checar("11b.2 ticker minusculo normalizado pra maiusculo", "WEGE3" in universo, f"(universo={universo})")
    _checar("11b.3 linha malformada 'NAO HA' NUNCA entra como ticker", "NÃO HÁ" not in universo and "NAO HA" not in universo,
            f"(universo={universo})")
    _checar("11b.4 token sem formato de ticker B3 (sem digito) descartado", "XYZ" not in universo, f"(universo={universo})")
    _checar("11b.5 B3SA3 (ticker REAL com digito dentro do codigo-base) nao e' excluido por engano",
            "B3SA3" in universo, f"(universo={universo})")
    _checar("11b.6 codigo puramente numerico ('0'/'00000', sem nenhuma letra) nunca e' um ticker",
            "0" not in universo and "00000" not in universo, f"(universo={universo})")


def test_11c_tickers_com_cnpj_cvm_reaproveita_fallback_do_mapa_ticker_quando_cvm_falha():
    """tickers_com_cnpj_cvm nao tem fallback proprio - herda de
    _mapa_ticker_cnpj (mesmo cache/resiliencia, zero logica duplicada):
    uma falha do FCA depois de 1 sucesso reaproveita o universo anterior,
    nunca vira set() vazio por 24h (mesma classe de bug do teste 11)."""
    _limpar_cache_fca_ipe()
    import pandas as pd

    df_fca = pd.DataFrame({"Codigo_Negociacao": ["VALE3"], "CNPJ_Companhia": ["33.592.510/0001-54"]})
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_fca), \
         patch.object(cvm_mod, "registrar_tentativa"):
        primeiro = cvm_mod.tickers_com_cnpj_cvm()

    cvm_mod._mapa_ticker_cnpj.clear()  # simula o TTL de 24h expirando
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=None), \
         patch.object(cvm_mod, "registrar_tentativa"):
        segundo = cvm_mod.tickers_com_cnpj_cvm()

    _checar("11c.1 primeira chamada tem VALE3", "VALE3" in primeiro, f"(primeiro={primeiro})")
    _checar("11c.2 falha transitoria NAO esvazia o universo - reaproveita o anterior",
            segundo == primeiro and segundo != set(), f"(segundo={segundo})")


def test_12_ipe_falha_apos_sucesso_reaproveita_ultimo_ipe_valido_do_mesmo_ano():
    """Mesmo bug/fix do teste 11, agora pro IPE (_ipe_ano) - o fallback e'
    POR ANO (nao um dict global), confirmando que o ano certo e'
    reaproveitado."""
    _limpar_cache_fca_ipe()
    import pandas as pd

    df_ipe_2026 = pd.DataFrame({
        "CNPJ_Companhia": ["33.000.167/0001-01"], "Categoria": ["Fato Relevante"],
        "Tipo": ["Fato Relevante"], "Especie": [""], "Assunto": ["Teste"],
        "Data_Referencia": ["2026-10-01"], "Data_Entrega": ["2026-10-01"], "Link_Download": ["https://x"],
    })
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_ipe_2026), \
         patch.object(cvm_mod, "registrar_tentativa"):
        primeiro = cvm_mod._ipe_ano(2026)

    cvm_mod._ipe_ano.clear()  # simula o TTL de 6h expirando
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=None), \
         patch.object(cvm_mod, "registrar_tentativa") as mock_reg:
        segundo = cvm_mod._ipe_ano(2026)

    _checar("12a primeira chamada (sucesso) tem 1 linha", primeiro is not None and len(primeiro) == 1)
    _checar("12b falha transitoria NAO retorna None - reaproveita o IPE bom anterior do MESMO ano",
            segundo is not None and segundo.equals(primeiro), f"(segundo={segundo})")
    _checar("12c registra execucao_ok=False (tentativa falhou de verdade, so' o retorno foi amortecido)",
            mock_reg.call_args.kwargs.get("execucao_ok") is False, f"(call={mock_reg.call_args})")


def test_13_ipe_primeira_falha_sem_nenhum_sucesso_anterior_continua_none():
    """Garante que o fallback nao inventa dado: se NUNCA houve um IPE bom
    pra esse ano, a falha continua None (nao {} nem DataFrame vazio
    fabricado)."""
    _limpar_cache_fca_ipe()
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=None), \
         patch.object(cvm_mod, "registrar_tentativa"):
        resultado = cvm_mod._ipe_ano(2026)
    _checar("13 sem sucesso anterior pra esse ano -> None (nunca inventa)", resultado is None)


def test_14_testar_conexao_reflete_falha_real_mesmo_com_fallback_disponivel():
    """Achado real corrigido junto com o fix de cache-preso (12/13): se
    testar_conexao() continuasse chamando _ipe_ano (que agora amortece
    falha com dado antigo), o painel DIAGNOSTICO DE FONTES mostraria
    "CVM: OK" com a fonte genuinamente fora do ar - por isso
    testar_conexao usa _baixar_csv_do_zip DIRETO, sem o fallback."""
    _limpar_cache_fca_ipe()
    import pandas as pd

    df_ipe = pd.DataFrame({"CNPJ_Companhia": ["x"], "Categoria": ["Fato Relevante"]})
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_ipe), \
         patch.object(cvm_mod, "registrar_tentativa"):
        cvm_mod._ipe_ano(datetime.now(cvm_mod._TZ_SP).year)  # popula o cache de fallback

    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=None):
        ok, detalhe = cvm_mod.testar_conexao()

    _checar("14 testar_conexao detecta a falha real, nao mascarada pelo fallback",
            ok is False, f"(ok={ok}, detalhe={detalhe})")


def test_15_fca_ano_malformado_nao_aborta_fallback_para_ano_anterior():
    """Se o dump do ano corrente vier com esquema inesperado, tenta o ano
    anterior e sinaliza coleta parcial em vez de abortar com KeyError."""
    _limpar_cache_fca_ipe()
    import pandas as pd
    df_ruim = pd.DataFrame({"Ticker": ["PETR4"], "CNPJ": ["x"]})
    df_bom = pd.DataFrame({"Codigo_Negociacao": ["VALE3"], "CNPJ_Companhia": ["33.592.510/0001-54"]})
    with patch.object(cvm_mod, "_baixar_csv_do_zip", side_effect=[df_ruim, df_bom]), \
         patch.object(cvm_mod, "registrar_tentativa") as mock_reg:
        mapa = cvm_mod._mapa_ticker_cnpj()
    _checar("15a esquema ruim do ano corrente nao aborta o fallback", mapa.get("VALE3") == "33.592.510/0001-54", f"(mapa={mapa})")
    _checar("15b sucesso de fallback fica marcado como parcial",
            mock_reg.call_args.kwargs.get("parcial") is True, f"(call={mock_reg.call_args})")


def test_16_ipe_esquema_malformado_nao_aborta_com_keyerror():
    """Download HTTP bem sucedido mas CSV sem colunas nucleares e falha
    de parse semantico: retorna fallback do mesmo ano (ou None) e registra erro."""
    _limpar_cache_fca_ipe()
    import pandas as pd
    df_ruim = pd.DataFrame({"Ticker": ["PETR4"], "Assunto": ["x"]})
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_ruim), \
         patch.object(cvm_mod, "registrar_tentativa") as mock_reg:
        resultado = cvm_mod._ipe_ano(2026)
    _checar("16a IPE malformado sem cache anterior retorna None, sem excecao", resultado is None, f"(resultado={resultado})")
    _checar("16b registra falha de execucao", mock_reg.call_args.kwargs.get("execucao_ok") is False, f"(call={mock_reg.call_args})")


def test_17_documentos_brutos_sem_coluna_tipo_nao_quebra_e_filtra_resultados():
    """Regressao do bug de 2026-10-13: respostas IPE sem a coluna Tipo
    nao podem gerar KeyError; categorias de resultados sem classificacao
    devem ser excluidas, preservando fatos relevantes."""
    import pandas as pd

    _limpar_cache_fca_ipe()
    cnpj = "33.000.167/0001-01"
    df_sem_tipo = pd.DataFrame({
        "CNPJ_Companhia": [cnpj, cnpj],
        "Categoria": ["Fato Relevante", "Dados Econômico-Financeiros"],
        "Assunto": ["Fato relevante de teste", "Resultado sem tipo"],
    })
    df_vazio = pd.DataFrame(columns=["CNPJ_Companhia", "Categoria"])
    with patch.object(cvm_mod, "_ipe_ano", side_effect=[df_sem_tipo, df_vazio]):
        documentos = cvm_mod._documentos_brutos(cnpj)

    _checar("17a IPE sem coluna Tipo nao gera excecao e retorna documentos", documentos is not None)
    _checar("17b fato relevante e preservado, resultado sem Tipo e excluido",
            len(documentos) == 1 and documentos[0]["Categoria"] == "Fato Relevante",
            f"(documentos={documentos})")


def test_18_csna3_bpac11_cmin3_corrigidos_mesmo_quando_fca_reporta_codigo_legado():
    """Bug real (auditoria Fase 2/Comite, 23/11/2026): obter_cnpj('CSNA3')
    retornava None porque a propria CIA SIDERURGICA NACIONAL preenche seu
    FCA com o codigo numerico legado "4030" em vez do ticker real "CSNA3"
    (confirmado baixando o FCA real da CVM - ano 2026 - e cruzando CNPJ
    por Nome_Empresarial, 24/11/2026) - isso quebrava o Earnings Reviewer
    (data/earnings/reviewer.py) e qualquer calendario/evento pra esse
    ticker liquido do Ibovespa. _CORRECOES_TICKER_CNPJ cobre este e mais 2
    casos confirmados pela mesma varredura (BPAC11, CMIN3) - ver comentario
    da constante em data/cvm.py pro porque cada um ficava de fora."""
    _limpar_cache_fca_ipe()
    import pandas as pd
    # Simula o FCA REAL: Codigo_Negociacao e' o codigo legado/placeholder
    # que essas 3 empresas preenchem no proprio cadastro, nunca o ticker
    # CSNA3/BPAC11/CMIN3 negociado na B3.
    df_fca = pd.DataFrame({
        "Codigo_Negociacao": ["PETR4", "4030", "000000", "25585"],
        "CNPJ_Companhia": ["33.000.167/0001-01", "33.042.730/0001-04",
                            "30.306.294/0001-45", "08.902.291/0001-15"],
    })
    with patch.object(cvm_mod, "_baixar_csv_do_zip", return_value=df_fca), \
         patch.object(cvm_mod, "registrar_tentativa"):
        cnpj_csna3 = cvm_mod.obter_cnpj("CSNA3")
        cnpj_bpac11 = cvm_mod.obter_cnpj("BPAC11")
        cnpj_cmin3 = cvm_mod.obter_cnpj("CMIN3")
        cnpj_petr4 = cvm_mod.obter_cnpj("PETR4")  # regressao - resto do mapa intacto

    _checar("18a CSNA3 resolve pro CNPJ real da Cia Siderurgica Nacional (nao mais None)",
            cnpj_csna3 == "33.042.730/0001-04", f"(cnpj={cnpj_csna3})")
    _checar("18b BPAC11 resolve pro CNPJ real do Bco BTG Pactual",
            cnpj_bpac11 == "30.306.294/0001-45", f"(cnpj={cnpj_bpac11})")
    _checar("18c CMIN3 resolve pro CNPJ real da CSN Mineracao",
            cnpj_cmin3 == "08.902.291/0001-15", f"(cnpj={cnpj_cmin3})")
    _checar("18d PETR4 (ja' presente no FCA sem precisar de correcao) continua funcionando",
            cnpj_petr4 == "33.000.167/0001-01", f"(cnpj={cnpj_petr4})")


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("test_") and callable(fn):
            try:
                fn()
            except AssertionError:
                pass  # ja' registrado em _FALHAS por _checar

    print()
    if _FALHAS:
        print(f"FALHARAM {len(_FALHAS)}: {_FALHAS}")
        sys.exit(1)
    print("TODOS OS TESTES DE DATA/CVM.PY PASSARAM")


def test_17_excecao_em_ticker_nao_aborta_watchlist_cvm():
    doc = {"ticker": "VALE3", "data": "2026-10-13", "tipo": "FATO RELEVANTE", "assunto": "teste"}
    with (
        patch.object(cvm_mod, "obter_documentos_cvm", side_effect=[RuntimeError("falha isolada"), [doc]]),
        patch.object(cvm_mod, "salvar_documentos", return_value=(True, None)),
        patch.object(cvm_mod, "logging") as mock_logging,
    ):
        todos, falhas = cvm_mod.obter_documentos_watchlist(["BAD1", "VALE3"])
    _checar("17a CVM continua no segundo ticker", len(todos) == 1 and todos[0]["ticker"] == "VALE3")
    _checar("17b falha do primeiro ticker e reportada", falhas == ["BAD1"])
    _checar("17c excecao fica registrada no log", mock_logging.exception.called)


def test_9_watchlist_registra_sucesso_e_persistencia():
    _limpar_cache()
    documento = {
        "ticker": "PETR4", "data": "2026-10-13", "tipo": "FATO_RELEVANTE",
        "tipo_label": "Fato Relevante", "categoria_original": "Fato Relevante",
        "assunto": "Comunicado teste", "data_referencia": None,
        "link": "https://cvm.example/doc.pdf", "destaque": True,
    }
    with patch.object(cvm_mod, "obter_documentos_cvm", return_value=[documento]), \
         patch.object(cvm_mod, "salvar_documentos", return_value=(True, None)), \
         patch.object(cvm_mod, "registrar_tentativa") as registrar:
        documentos, falhas = cvm_mod.obter_documentos_watchlist(["PETR4"])
    _checar("9a watchlist retorna documento e sem falhas", len(documentos) == 1 and falhas == [])
    _checar("9b watchlist registra execução e persistência confirmadas",
            registrar.call_count == 1 and
            registrar.call_args.kwargs.get("execucao_ok") is True and
            registrar.call_args.kwargs.get("persistencia_ok") is True and
            registrar.call_args.kwargs.get("registros_novos") == 1)


def test_10_watchlist_registra_coleta_parcial_quando_ticker_falha():
    _limpar_cache()
    documento = {
        "ticker": "PETR4", "data": "2026-10-13", "tipo": "FATO_RELEVANTE",
        "tipo_label": "Fato Relevante", "categoria_original": "Fato Relevante",
        "assunto": "Comunicado teste", "data_referencia": None,
        "link": "https://cvm.example/doc.pdf", "destaque": True,
    }
    with patch.object(cvm_mod, "obter_documentos_cvm",
                      side_effect=lambda ticker: [documento] if ticker == "PETR4" else None), \
         patch.object(cvm_mod, "salvar_documentos", return_value=(True, None)), \
         patch.object(cvm_mod, "registrar_tentativa") as registrar:
        documentos, falhas = cvm_mod.obter_documentos_watchlist(["PETR4", "VALE3"])
    kwargs = registrar.call_args.kwargs
    _checar("10a preserva documento válido e identifica ticker com falha",
            len(documentos) == 1 and falhas == ["VALE3"])
    _checar("10b painel registra coleta parcial, sem chamar de sucesso completo",
            kwargs.get("execucao_ok") is True and kwargs.get("parcial") is True and
            "1/2 ticker(s)" in kwargs.get("erro", ""))


# ============================================================
# Falha de versionamento do CVM registrada NA LINHA DO CVM (bug real
# achado na revisao independente da PR #367): data/cvm.py usa o MESMO
# store.salvar_itens das casas de research. Na 1a versao da correcao o
# motivo da falha ficava num estado de modulo de store.py pra ser
# consumido depois, e o CVM nunca consumia - a falha (a) nunca era
# registrada em lugar nenhum e (b) ficava de residuo pra proxima casa de
# research do mesmo processo, que a reportava como se fosse erro proprio
# (atribuicao errada real na SAUDE DOS DADOS). Agora o motivo volta no
# RETORNO de salvar_itens/salvar_documentos e o CVM registra o seu.
# ============================================================

def test_11_falha_de_versionamento_do_cvm_e_registrada_na_linha_do_cvm():
    _limpar_cache()
    documento = {
        "ticker": "PETR4", "data": "2026-11-26", "tipo": "FATO_RELEVANTE",
        "assunto": "Fato Relevante X", "link": "https://cvm.example/doc.pdf",
    }
    motivo = "VERSIONAMENTO: consulta das versoes atuais falhou em 5/5 lote(s)"
    with patch.object(cvm_mod, "obter_documentos_cvm", return_value=[documento]), \
         patch.object(cvm_mod, "salvar_documentos", return_value=(True, motivo)), \
         patch.object(cvm_mod, "registrar_tentativa") as registrar:
        documentos, falhas = cvm_mod.obter_documentos_watchlist(["PETR4"])
    kwargs = registrar.call_args.kwargs
    _checar("11a coleta em si nao e' rebaixada (documento coletado e persistido)",
            len(documentos) == 1 and falhas == [] and kwargs.get("execucao_ok") is True
            and kwargs.get("persistencia_ok") is True)
    _checar("11b a falha de versionamento chega a registrar_tentativa DO CVM",
            kwargs.get("parcial") is True and motivo in (kwargs.get("erro") or ""),
            f"(kwargs={kwargs})")


def test_12_versionamento_ok_no_cvm_nunca_marca_parcial():
    _limpar_cache()
    documento = {
        "ticker": "PETR4", "data": "2026-11-26", "tipo": "FATO_RELEVANTE",
        "assunto": "Fato Relevante X", "link": "https://cvm.example/doc.pdf",
    }
    with patch.object(cvm_mod, "obter_documentos_cvm", return_value=[documento]), \
         patch.object(cvm_mod, "salvar_documentos", return_value=(True, None)), \
         patch.object(cvm_mod, "registrar_tentativa") as registrar:
        cvm_mod.obter_documentos_watchlist(["PETR4"])
    kwargs = registrar.call_args.kwargs
    _checar("12 caminho normal continua sucesso completo (nada de parcial sem motivo real)",
            kwargs.get("parcial") is False and kwargs.get("erro") is None, f"(kwargs={kwargs})")

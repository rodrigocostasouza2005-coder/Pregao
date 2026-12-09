# -*- coding: utf-8 -*-
"""Configuracoes globais do PREGAO: tickers padrao, temas, preferencias, paths."""

import os
from pathlib import Path

# --- Paths -------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
CACHE_DIR.mkdir(exist_ok=True)

# --- Watchlist padrao (usuario sem preferencias salvas / banco fora do ar)
TICKERS_PADRAO = ["PETR4", "VALE3", "ITUB4"]

# --- Mapa ticker -> nome da empresa: SO excecoes onde o longName do
# yfinance (fonte principal, ver data/prices.py) nao da conta - o "S.A."
# nao esta no final ("Petroleo Brasileiro S.A. - Petrobras") ou o
# yfinance simplesmente nao retorna nada pro ticker. Todo o resto vem
# automatico do yfinance, sem precisar cadastrar aqui.
TICKER_NOME = {
    "PETR4": "Petrobras",
    "PETR3": "Petrobras",
    "B3SA3": "B3",
    # AZUL54 (achado real, auditoria missao coletores 2026-10-13): o
    # yfinance nao resolve esse ticker (ver comentario mais abaixo sobre
    # AZUL4->AZUL54), entao data/news.py:_nome_curto cai pro nome_empresa
    # vindo do yfinance - que vem vazio - e NENHUMA materia que cita a
    # empresa pelo nome ("Azul anuncia...", sem o ticker literal no
    # titulo) era reconhecida como relevante no feed por watchlist
    # (data/news.py:_relevante). O fix anterior (246dff1) so' corrigiu a
    # TAG de ticker em manchete no TOP MERCADO (_SUFIXOS_TICKER_VALIDOS),
    # caminho de codigo diferente - esse aqui ficou descoberto.
    "AZUL54": "Azul",
}

# --- Cadastro unificado de ativos (FASE 3 - expansao B3 + EUA, auditoria
# 2026-10-09) -----------------------------------------------------------
#
# Por que isso existe: `data/prices.py:_para_symbol_yf` SEMPRE colava
# ".SA" em qualquer ticker sem sufixo (unico comportamento ate agora,
# so' B3) - "NVDA" virava "NVDA.SA" (invalido no Yahoo Finance) e
# quebrava silenciosamente (yfinance so' retorna vazio, nunca excecao
# clara). Confirmado na auditoria: nao existe HOJE nenhum conceito de
# mercado/pais/moeda em lugar nenhum do codigo - tudo assume B3/BRL
# implicitamente.
#
# Grupo-piloto (pedido explicito do Rodrigo) pra validar o fluxo
# internacional de ponta a ponta sem reescrever a base de tickers B3
# inteira (IBOVESPA_SETORES/TICKER_ALIASES continuam so' B3, sem
# duplicacao): qualquer ticker FORA deste dict continua exatamente como
# antes (default B3/.SA/BRL, zero mudanca de comportamento) - so' os
# tickers cadastrados aqui ganham tratamento de mercado estrangeiro.
# Ativos de REGRESSAO (PETR4/VALE3/ITUB4/WEGE3) de proposito NAO entram
# aqui: continuam no caminho padrao B3, validando que nada quebrou.
ATIVOS_CADASTRO_US = {
    "NVDA": {"mercado": "NASDAQ", "pais": "EUA", "moeda": "USD", "simbolo_provedor": "NVDA"},
    "AAPL": {"mercado": "NASDAQ", "pais": "EUA", "moeda": "USD", "simbolo_provedor": "AAPL"},
    "MSFT": {"mercado": "NASDAQ", "pais": "EUA", "moeda": "USD", "simbolo_provedor": "MSFT"},
}

# fuso do mercado de cada moeda suportada - so' usado onde o caller
# precisa diferenciar horario de pregao (ex: status aberto/fechado) e
# JA' sabe tratar mais de um fuso; a maioria do app ainda assume
# America/Sao_Paulo pra tudo (ver BACKLOG.md, pendencia registrada -
# nao mudado nesta sessao por ser mudanca maior de UI/status bar).
FUSO_POR_MERCADO = {
    "B3": "America/Sao_Paulo",
    "NASDAQ": "America/New_York",
    "NYSE": "America/New_York",
}

PREFIXO_MOEDA = {"BRL": "R$", "USD": "US$"}


def info_ativo(ticker: str) -> dict:
    """Cadastro unificado - {ticker, mercado, pais, moeda,
    simbolo_provedor} pra QUALQUER ticker. Default (nao cadastrado em
    ATIVOS_CADASTRO_US) e' B3/Brasil/BRL, simbolo_provedor=ticker (quem
    usa aplica o sufixo .SA - ver data/prices.py:_para_symbol_yf) -
    mesmo comportamento de sempre, preservado por design pra nao quebrar
    nenhum ticker B3 existente."""
    ticker = ticker.strip().upper()
    extra = ATIVOS_CADASTRO_US.get(ticker)
    if extra:
        return {"ticker": ticker, **extra}
    return {"ticker": ticker, "mercado": "B3", "pais": "Brasil", "moeda": "BRL", "simbolo_provedor": ticker}

# --- Termos extras pra busca de noticias (data/news.py:obter_noticias) --
# SO pra tickers onde o nome/ticker que a fonte de noticias usa e'
# DIFERENTE do que o yfinance/B3 usam - o caso mais comum e' BDR de
# empresa estrangeira: o ticker local (ex: MELI34) so' existe na B3, a
# cobertura de imprensa (BR ou internacional) nunca menciona "MELI34" -
# ela fala do ticker/nome originais (MELI, MercadoLibre, Mercado Livre).
# Generico por design: qualquer ticker pode ganhar aliases aqui sem
# mexer em nenhuma logica de busca/relevancia (data/news.py so' consulta
# esse dict, nao tem "if ticker == X" em lugar nenhum) - ausente = sem
# aliases extras, comportamento igual a antes (so' nome do yfinance +
# ticker local).
TICKER_ALIASES = {
    "MELI34": ["MELI", "Mercado Livre", "MercadoLibre"],
    "NFLX34": ["NFLX", "Netflix"],
    "AAPL34": ["AAPL", "Apple"],
    "GOGL34": ["GOOGL", "Alphabet", "Google"],
    "AMZO34": ["AMZN", "Amazon"],
    "MSFT34": ["MSFT", "Microsoft"],
    "TSLA34": ["TSLA", "Tesla"],
    "NVDC34": ["NVDA", "Nvidia"],
    "DISB34": ["DIS", "Disney"],
    "COCA34": ["KO", "Coca-Cola"],
    "ROXO34": ["NU", "Nu Holdings", "Nubank"],
}

# --- Temas visuais (estetica terminal financeiro) -----------------------
# cada tema define as mesmas chaves; viram variaveis CSS (:root) em runtime
TEMAS = {
    # AMBAR: paleta Bloomberg revisada (missao de reformulacao, 2026-11-17)
    # - destaque/ambar e' bit-a-bit o mesmo de antes (#FFA028), o resto
    # ganhou um vies frio-azulado (fundo/texto) e sinal dessaturado
    # (alta/baixa saem do "neon de terminal" pra tom mais sobrio, tipo
    # Tailwind green-500/red-500) + uma 3a camada tonal ("grafite") que
    # antes nao existia - fundo e painel eram quase indistinguiveis
    # (#000000 vs #0A0A0A). "grafite" fica entre fundo e painel (sidebar,
    # metricas, header fixo - ver app.py/style.css).
    "AMBAR": {
        "fundo": "#080A0D", "grafite": "#11151A", "painel": "#171C22", "borda": "#262D36",
        "destaque": "#FFA028", "alta": "#22C55E", "baixa": "#EF4444",
        "neutro": "#E6EAF0", "cinza": "#89929E", "ciano": "#3FC1FF",
    },
    # FOSFORO/AZUL/CLARO: só ganharam a chave "grafite" nova (camada
    # intermediaria consistente com a propria tonalidade de cada tema) -
    # fundo/painel/destaque/alta/baixa de cada um NAO foram tocados, a
    # reformulacao pedida era so' pro tema AMBAR (padrao).
    "FOSFORO": {
        "fundo": "#000000", "grafite": "#0D1A0F", "painel": "#0A0A0A", "borda": "#1F3320",
        "destaque": "#33FF66", "alta": "#33FF66", "baixa": "#FF3B3B",
        "neutro": "#CFFFDA", "cinza": "#6FA37B", "ciano": "#33FF66",
    },
    "AZUL": {
        "fundo": "#00111A", "grafite": "#001420", "painel": "#001826", "borda": "#123044",
        "destaque": "#4FC3F7", "alta": "#00D26A", "baixa": "#FF3B3B",
        "neutro": "#DCEEFB", "cinza": "#5C8AA3", "ciano": "#4FC3F7",
    },
    "CLARO": {
        "fundo": "#F5F5F0", "grafite": "#EDEDE6", "painel": "#FFFFFF", "borda": "#CCCCCC",
        "destaque": "#B36B00", "alta": "#0A8F4C", "baixa": "#C4291C",
        "neutro": "#111111", "cinza": "#555555", "ciano": "#0072B2",
    },
}

DENSIDADES = {"COMPACTA": "0.4rem", "CONFORTAVEL": "1rem"}
FONTES = {"P": "0.78rem", "M": "0.9rem", "G": "1.05rem"}

# --- Intervalo de atualizacao automatica dos paineis de cotacao (segundos)
INTERVALOS_ATUALIZACAO = {"30S": 30, "1MIN": 60, "5MIN": 300}

# --- Indices/moedas da ticker tape: rotulo -> simbolo do yfinance -------
INDICES_TICKER_TAPE = {
    "IBOVESPA": "^BVSP",
    "DOLAR": "USDBRL=X",
    "EURO": "EURBRL=X",
}
SIMBOLO_IBOVESPA = "^BVSP"  # usado na comparacao de desempenho no grafico

# --- Classificacao setorial + fallback do Ibovespa (aba MERCADO) -------
# A partir de 2026-09-28 (ver data/ibovespa.py), a LISTA de tickers real
# do IBOVESPA vem direto da API oficial da B3 (composicao verdadeira,
# ~76 papeis, atualizada automaticamente) - este dict nao e' mais "a
# composicao do Ibovespa". Ele agora serve dois papeis: (1) mapa
# ticker->setor pra aba MERCADO e pra qualquer consumidor que precise de
# classificacao setorial/comparaveis (a B3 nao retorna classificacao
# setorial nesse endpoint, entao setor continua sendo curadoria manual -
# ticker novo sem entrada aqui cai em "Outros", nao inventa setor); (2)
# fallback de universo de tickers se a B3 estiver fora do ar (ver
# data/ibovespa.py:obter_composicao_oficial).
#
# Expansão pra alem do Ibovespa (2026-12-07): desde essa missao, este
# dict NAO cobre so' o Ibovespa - inclui tambem todo ticker do IBrA
# (Indice Brasil Amplo, indice real da B3, superset confirmado do IBrX
# 100 e do Ibovespa) que ainda nao tivesse entrada aqui, pra cobrir
# empresas listadas na B3 mas fora do Ibovespa (ex: TFCO4/Track & Field -
# ver bloco "Expansão do universo curado" logo abaixo das linhas
# originais do Ibovespa, pro racional completo e a lista ticker-a-
# ticker). Atualize conforme rebalanceamentos (https://www.b3.com.br,
# composicao das carteiras teoricas IBOV/IBrA) - e' so' um dict.
IBOVESPA_SETORES = {
    "PETR4": "Petróleo e Gás", "PETR3": "Petróleo e Gás", "PRIO3": "Petróleo e Gás",
    "BRAV3": "Petróleo e Gás", "UGPA3": "Petróleo e Gás", "CSAN3": "Petróleo e Gás",
    "VBBR3": "Petróleo e Gás",
    "VALE3": "Mineração e Siderurgia", "GGBR4": "Mineração e Siderurgia",
    "CSNA3": "Mineração e Siderurgia", "USIM5": "Mineração e Siderurgia",
    "GOAU4": "Mineração e Siderurgia", "BRAP4": "Mineração e Siderurgia",
    "CMIN3": "Mineração e Siderurgia",
    "ITUB4": "Bancos", "BBDC4": "Bancos", "BBDC3": "Bancos", "BBAS3": "Bancos",
    "SANB11": "Bancos", "BPAC11": "Bancos",
    "B3SA3": "Bancos e Serviços Financeiros", "ITSA4": "Bancos e Serviços Financeiros",
    "BBSE3": "Seguros", "PSSA3": "Seguros", "CXSE3": "Seguros",
    "MGLU3": "Varejo", "LREN3": "Varejo", "RENT3": "Varejo", "ASAI3": "Varejo",
    "AZZA3": "Varejo", "PCAR3": "Varejo", "CEAB3": "Varejo", "VIVA3": "Varejo",
    # ALPA4 (Alpargatas/Havaianas) - achado real 2026-11-16: ausente aqui
    # enquanto PETR4/EMBJ3/VIVA3 (mesma Carteira Recomendada) tinham setor
    # normal, única causa raiz: faltava entrada neste dict (nunca um
    # problema de sufixo de ticker ou de fonte de dado). Classificado como
    # "Varejo" pra manter consistência com AZZA3 (Arezzo&Co, mesmo
    # segmento calçados/vestuário) e com data/news_setores.py, que já
    # agrupa ALPA4 junto de AZZA3/CEAB3/VIVA3 no setor "VAREJO".
    "ALPA4": "Varejo",
    "AXIA3": "Energia Elétrica", "EQTL3": "Energia Elétrica",
    "CMIG4": "Energia Elétrica", "CPLE3": "Energia Elétrica", "ENEV3": "Energia Elétrica",
    "SBSP3": "Saneamento", "CPFE3": "Energia Elétrica", "AURE3": "Energia Elétrica",
    "ENGI11": "Energia Elétrica", "EGIE3": "Energia Elétrica", "ISAE4": "Energia Elétrica",
    "TAEE11": "Energia Elétrica", "CSMG3": "Saneamento",
    "VIVT3": "Telecomunicações", "TIMS3": "Telecomunicações",
    "JBSS32": "Agro e Alimentos", "MBRF3": "Agro e Alimentos",
    "SMTO3": "Agro e Alimentos", "BEEF3": "Agro e Alimentos",
    "SUZB3": "Papel e Celulose", "KLBN11": "Papel e Celulose",
    "WEGE3": "Bens de Capital e Industrial", "EMBJ3": "Bens de Capital e Industrial",
    "POMO4": "Bens de Capital e Industrial",
    "RAIL3": "Transporte e Logística", "MOTV3": "Transporte e Logística",
    "ECOR3": "Transporte e Logística", "VAMO3": "Transporte e Logística",
    "ABEV3": "Bebidas",
    "HAPV3": "Saúde", "RDOR3": "Saúde", "RADL3": "Saúde", "FLRY3": "Saúde",
    "HYPE3": "Saúde", "SMFT3": "Saúde",
    "NATU3": "Higiene e Beleza",
    "TOTS3": "Tecnologia", "LWSA3": "Tecnologia", "POSI3": "Tecnologia",
    "CYRE3": "Construção Civil", "EZTC3": "Construção Civil", "MRVE3": "Construção Civil",
    "CURY3": "Construção Civil", "DIRR3": "Construção Civil", "TEND3": "Construção Civil",
    "MULT3": "Shoppings e Imóveis", "IGTI11": "Shoppings e Imóveis", "ALOS3": "Shoppings e Imóveis",
    "CVCB3": "Turismo e Lazer",
    "COGN3": "Educação", "YDUQ3": "Educação",
    # --- Expansão do universo curado para alem do Ibovespa (2026-12-07) ---
    # Até aqui, as linhas acima cobriam só a composição do Ibovespa (~85
    # papéis). Achado real levantado pelo Rodrigo: Track & Field (TFCO4) é
    # listada na B3, mas nunca esteve no Ibovespa - ficava fora de
    # classificação setorial/comparáveis/radar por esse motivo, não por
    # bug. Critério objetivo escolhido pra decidir QUAIS tickers somar
    # (não subjetivo, não "cabe o exemplo do Rodrigo"): IBrA (Índice
    # Brasil Amplo), índice real e oficialmente mantido pela B3,
    # confirmado via chamada real ao MESMO endpoint público já usado por
    # data/ibovespa.py (GetPortfolioDay, index=IBRA em vez de IBOV),
    # coletado em 2026-12-07 - 148 tickers, superset estrito confirmado
    # dos 100 tickers do IBrX 100 (index=IBXX, também testado na mesma
    # sessão) e do Ibovespa. TFCO4 NÃO está no IBrX 100 (só 100 papéis
    # mais negociados) - por isso o critério usado é o IBrA, não o IBrX
    # 100: é o índice real mais amplo da B3 que inclui o exemplo concreto
    # do Rodrigo sem precisar de nenhum critério ad-hoc. As 65 linhas
    # abaixo são exatamente IBrA − (tickers já cobertos acima) - cada uma
    # confirmada via yfinance real (nome da empresa + setor/indústria do
    # provedor, sem nenhuma falha de resolução) antes de entrar aqui.
    # Classificadas SEMPRE num dos 21 rótulos de setor já existentes
    # acima (nenhum rótulo novo criado) - alguns casos sem fonte de
    # classificação setorial oficial exigiram julgamento documentado:
    # ARML3/MILS3 (locação de equipamento pesado) ao lado de VAMO3 em
    # "Transporte e Logística"; AUAU3/GRND3/MOVI3/SBFG3/VULC3 ao lado de
    # RENT3/ALPA4 em "Varejo" (mesmo precedente já usado pra ALPA4);
    # DXCO3/RANI3 em "Papel e Celulose" (insumo florestal); UNIP6
    # (petroquímicos) em "Petróleo e Gás" ao lado de UGPA3/CSAN3 (mesmo
    # precedente de cadeia de valor ampla já usado nesse rótulo); OPCT3
    # (serviços marítimos ambientais) em "Bens de Capital e Industrial"
    # em vez de "Petróleo e Gás" - de propósito, pra não aplicar o guard
    # de commodity cíclica (ver valuation_setorial.py:_TERMOS_COMMODITY) a
    # uma empresa de serviço/contrato, não de preço de matéria-prima;
    # JHSF3/LOGG3 em "Shoppings e Imóveis" (imóveis comerciais, mesmo sem
    # ser "shopping" no sentido estrito). Ver PR de expansão pra lista
    # completa do racional ticker-a-ticker.
    "ABCB4": "Bancos", "BMGB4": "Bancos", "BRSR6": "Bancos", "ITUB3": "Bancos",
    "PINE4": "Bancos",
    "BRBI11": "Bancos e Serviços Financeiros",
    "IRBR3": "Seguros",
    "ALUP11": "Energia Elétrica",
    "ORVR3": "Saneamento", "SAPR11": "Saneamento",
    "DESK3": "Telecomunicações",
    "CAML3": "Agro e Alimentos", "MDIA3": "Agro e Alimentos",
    "SLCE3": "Agro e Alimentos", "SOJA3": "Agro e Alimentos",
    "TTEN3": "Agro e Alimentos",
    "DXCO3": "Papel e Celulose", "RANI3": "Papel e Celulose",
    "FRAS3": "Bens de Capital e Industrial", "GGPS3": "Bens de Capital e Industrial",
    "KEPL3": "Bens de Capital e Industrial", "LEVE3": "Bens de Capital e Industrial",
    "MYPK3": "Bens de Capital e Industrial", "OPCT3": "Bens de Capital e Industrial",
    "POMO3": "Bens de Capital e Industrial", "PRNR3": "Bens de Capital e Industrial",
    "RAPT4": "Bens de Capital e Industrial", "TUPY3": "Bens de Capital e Industrial",
    "ARML3": "Transporte e Logística", "HBSA3": "Transporte e Logística",
    "JSLG3": "Transporte e Logística", "MILS3": "Transporte e Logística",
    "SIMH3": "Transporte e Logística", "TGMA3": "Transporte e Logística",
    "DASA3": "Saúde", "PGMN3": "Saúde", "PNVL3": "Saúde", "QUAL3": "Saúde",
    "SAUD3": "Saúde",
    "BMOB3": "Tecnologia", "CASH3": "Tecnologia", "INTB3": "Tecnologia",
    "VLID3": "Tecnologia",
    "EVEN3": "Construção Civil", "LAVV3": "Construção Civil",
    "MDNE3": "Construção Civil", "PLPL3": "Construção Civil",
    "JHSF3": "Shoppings e Imóveis", "LOGG3": "Shoppings e Imóveis",
    "AUAU3": "Varejo", "GMAT3": "Varejo", "GRND3": "Varejo", "LJQQ3": "Varejo",
    "MOVI3": "Varejo", "RIAA3": "Varejo", "SBFG3": "Varejo", "TFCO4": "Varejo",
    "VULC3": "Varejo",
    "ANIM3": "Educação", "SEER3": "Educação", "VTRU3": "Educação",
    "CBAV3": "Mineração e Siderurgia", "FESA4": "Mineração e Siderurgia",
    "RECV3": "Petróleo e Gás", "UNIP6": "Petróleo e Gás",
}
# Tickers removidos por delisting/deslistagem sem substituto real
# (confirmado via WebSearch + yfinance, 2026-09-28 - achado a partir de
# um bug relatado pelo Rodrigo, JBSS3 nao encontrado na busca global):
# CRFB3 (Carrefour Brasil, delistado 30/05/2025, controlador francês
# fechou capital), AZUL4 (virou AZUL54, mas esse ticker tambem nao
# resolve no yfinance - nenhum substituto funcional encontrado). Ver
# CHANGELOG.md pra lista completa de renomeacoes (ELET3->AXIA3 etc.).

# --- Nomes curtos pros tickers mais comuns (IBOVESPA_SETORES +
# TICKER_ALIASES), pra busca/autocomplete de ativo (ui/busca.py) ------
# ESTATICO de proposito, como curadoria de nome "limpo" (a lista de
# TICKERS em si agora vem da B3 - ver data/ibovespa.py - mas o NOME
# oficial da B3 pode vir mais verboso, ex "PETROBRAS PN N2"; este dict
# da prioridade a um nome mais curto pros tickers mais conhecidos).
# Buscar nome via obter_nome_yf() (data/prices.py, 1 chamada de
# yfinance por ticker) pra' ~70 tickers de uma vez levaria dezenas de
# segundos no primeiro carregamento (confirmado
# na pratica: ~74 tickers, mais de 30s) e violaria a regra de nao bater
# em API repetidamente so' pra montar uma lista de busca. Nomes comuns
# (nao o razao social completo) das empresas mais conhecidas do
# Ibovespa + BDRs cadastrados - ticker fora daqui ainda funciona
# normalmente na busca (aparece so' o ticker, sem nome).
NOMES_ATIVOS_BUSCA = {
    "PETR4": "Petrobras", "PETR3": "Petrobras", "PRIO3": "PRIO",
    "BRAV3": "Brava Energia", "UGPA3": "Ultrapar", "CSAN3": "Cosan",
    "VALE3": "Vale", "GGBR4": "Gerdau", "CSNA3": "CSN", "USIM5": "Usiminas",
    "GOAU4": "Metalúrgica Gerdau",
    "ITUB4": "Itaú Unibanco", "BBDC4": "Bradesco", "BBAS3": "Banco do Brasil",
    "SANB11": "Santander Brasil", "BPAC11": "BTG Pactual", "B3SA3": "B3",
    "MGLU3": "Magazine Luiza", "LREN3": "Lojas Renner", "RENT3": "Localiza",
    "ASAI3": "Assaí", "AZZA3": "Azzas 2154 (Arezzo&Co)",
    "PCAR3": "Grupo Pão de Açúcar",
    "AXIA3": "Axia Energia (ex-Eletrobras)", "EQTL3": "Equatorial Energia",
    "CMIG4": "Cemig", "CPLE3": "Copel", "ENEV3": "Eneva",
    "SBSP3": "Sabesp", "CPFE3": "CPFL Energia", "AURE3": "Auren Energia",
    "VIVT3": "Telefônica Brasil (Vivo)", "TIMS3": "TIM",
    "JBSS32": "JBS (BDR)", "MBRF3": "Marfrig-BRF (MBRF)",
    "SMTO3": "São Martinho", "BEEF3": "Minerva",
    "SUZB3": "Suzano", "KLBN11": "Klabin",
    "WEGE3": "WEG", "EMBJ3": "Embraer",
    "RAIL3": "Rumo", "MOTV3": "Motiva (ex-CCR)", "ECOR3": "EcoRodovias",
    "ABEV3": "Ambev",
    "HAPV3": "Hapvida", "RDOR3": "Rede D'Or", "RADL3": "Raia Drogasil",
    "FLRY3": "Fleury", "HYPE3": "Hypera",
    "NATU3": "Natura",
    "TOTS3": "Totvs", "LWSA3": "Locaweb", "POSI3": "Positivo",
    "CYRE3": "Cyrela", "EZTC3": "Eztec", "MRVE3": "MRV",
    "MULT3": "Multiplan", "IGTI11": "Iguatemi",
    "CVCB3": "CVC",
    "MELI34": "MercadoLibre", "NFLX34": "Netflix", "AAPL34": "Apple",
    "GOGL34": "Alphabet (Google)", "AMZO34": "Amazon", "MSFT34": "Microsoft",
    "TSLA34": "Tesla", "NVDC34": "Nvidia", "DISB34": "Disney", "COCA34": "Coca-Cola",
    "ROXO34": "Nubank (Nu Holdings)",
    # grupo-piloto FASE 3 (acoes EUA nativas, cotadas em USD - ver
    # config.ATIVOS_CADASTRO_US) - diferente das BDRs acima (AAPL34/
    # MSFT34/NVDC34, cotadas em BRL na B3): mesma empresa, ativo e
    # mercado diferentes, aparecem como entradas separadas de proposito.
    "NVDA": "Nvidia (NASDAQ, USD)", "AAPL": "Apple (NASDAQ, USD)", "MSFT": "Microsoft (NASDAQ, USD)",
}

# --- Principais indices globais (aba MERCADO, painel MERCADOS GLOBAIS) --
INDICES_GLOBAIS = {
    "S&P 500": "^GSPC",
    "Nasdaq": "^IXIC",
    "Dow Jones": "^DJI",
    "FTSE 100 (Londres)": "^FTSE",
    "DAX (Frankfurt)": "^GDAXI",
    "Nikkei 225 (Tóquio)": "^N225",
    "Hang Seng (Hong Kong)": "^HSI",
    "Xangai (SSE)": "000001.SS",
}

# --- Cenario global (aba MACRO, painel CENARIO GLOBAL) - todos os symbols
# ja vem no formato exato que o yfinance espera (sem sufixo .SA), mesmo
# padrao de INDICES_GLOBAIS. Minerio de ferro (TIO=F, futuro SGX TSI CFR
# China) e Treasuries 10 anos (^TNX, ja em % a.a. direto - confirmado
# testando o historico real, sem precisar dividir por 10) testados e
# confirmados disponiveis no yfinance.
CENARIO_GLOBAL = {
    "Ouro": "GC=F",
    "Brent": "BZ=F",
    "WTI": "CL=F",
    "Minério de Ferro": "TIO=F",
    "Treasuries 10A": "^TNX",
    "VIX": "^VIX",
}

# --- Premissas automáticas de valuation (CAPM + crescimento sustentável) -
# missão "premissas automáticas sempre presentes" (2026-11-29): o DCF
# (data/coordenador_central/dcf.py) e o modelo setorial Gordon P/VP
# (data/coordenador_central/valuation_setorial.py) exigem premissas
# manuais (WACC/g/Ke) que, antes desta missão, só existiam quando um
# analista digitava na tela - o job noturno (jobs/comite_noturno.py)
# nunca passava nenhuma, então `sinal_comite` persistido nunca tinha
# preço-alvo próprio. Ver data/coordenador_central/premissas_automaticas.py
# pro motor que usa estas constantes.
#
# ERP_BRASIL: prêmio de risco de mercado Brasil (equity risk premium
# TOTAL, mercado maduro + risco-país), CONSTANTE documentada e
# atualizada manualmente - NUNCA recalculada por análise/ticker (Rodrigo
# aprova este número 1x, não a cada ticker).
#
# Fonte: Aswath Damodaran (NYU Stern) - dataset "Country Default Spreads
# and Risk Premiums", arquivo ctrypremJuly26.xlsx, baixado e lido
# diretamente (sessão real de rede, sem bloqueio, 2026-11-29) a partir de
# https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html
# (seção "Discount Rate Estimation" -> "Risk Premiums for Other
# Markets"). Vintage "Date of update: 2026-07-01" (planilha registra
# correção de default spreads em 2026-07-09) - é a atualização mais
# recente que Damodaran havia publicado até a data da coleta; a página
# HTML companion (ctryprem.html) ainda mostrava uma versão de janeiro/2026
# desatualizada nessa mesma data, por isso a planilha (não a página) foi
# a fonte usada.
#
# Linha "Brazil" da aba "ERPs by country" da planilha, classificação por
# RATING (Moody's) - metodologia-padrão/headline de Damodaran, não a
# variante por CDS:
#   Moody's rating: Ba1
#   Default spread (rating-based): 1,9932%
#   Country Risk Premium (CRP): 3,0984% (≈ 3,10%)
#   Prêmio de mercado maduro implícito (S&P 500, líquido do default
#   spread dos EUA): 4,20%
#   Total Equity Risk Premium Brasil = 4,20% + 3,10% = 7,2984% (≈ 7,30%)
#
# ERP_BRASIL já é o TOTAL (mercado maduro + CRP), em decimal, pronto pra
# usar direto no CAPM: Ke = Rf + beta × ERP_BRASIL - não soma mais nada
# por cima.
ERP_BRASIL = 0.0730
ERP_BRASIL_FONTE = "Aswath Damodaran (NYU Stern) — Country Default Spreads and Risk Premiums (ctrypremJuly26.xlsx)"
ERP_BRASIL_DATA_BASE = "atualização de 2026-07-01 (default spreads corrigidos em 2026-07-09)"
ERP_BRASIL_METODOLOGIA = (
    "ERP total Brasil = prêmio de mercado maduro implícito do S&P 500 (4,20%) + country risk premium "
    "de Brasil por rating Moody's Ba1 (3,10%, default spread de 1,99% escalado pela volatilidade "
    "relativa do mercado de ações). Constante fixa do projeto (não recalculada por ticker) até Rodrigo "
    "aprovar uma atualização."
)

# --- Taxa de juros real neutra (Rf NORMALIZADA pro CAPM de perpetuidade) -
# missão "normalizar Rf de perpetuidade" (2026-12-09, decisão explícita do
# Rodrigo). CAUSA RAIZ que esta constante corrige (ver docs/auditoria-pvp-
# gordon-bancos-20261207.md): até esta missão, Ke automático usava o
# vértice de 5 anos da curva prefixada ANBIMA À VISTA (premissas_
# automaticas.py:_rf_5anos) como Rf - um número que reflete o ciclo de
# juros HOJE (incl. aperto monetário temporário, ~14,6% a.a. em
# 2026-12-09), usado como taxa de desconto de um modelo de PERPETUIDADE
# (DCF: mesmo Ke desconta os 5 anos explícitos E o valor terminal; P/VP
# Gordon: 100% perpetuidade, sem período explícito nenhum) - inconsistente
# por desenho: tratava o patamar cíclico de hoje como válido pra sempre.
# Isso produzia Ke estruturalmente entre 20-28% pra qualquer banco (gap de
# 15-21 p.p. contra o teto de crescimento perpétuo ~6,9%), mesmo quando o
# modelo em si (beta, ROE, teto macro) estava correto - achado confirmado
# com dado real em 6 bancos/seguradoras na auditoria de 2026-12-07.
#
# INVESTIGAÇÃO (2026-12-09, antes de implementar): testada a opção de
# suavizar a Rf com uma MÉDIA histórica de vários anos da própria curva
# ANBIMA (data/macro.py:obter_curva_pre) - descartada por FALTA DE DADO
# REAL: o endpoint ANBIMA ETTJ só mantém uma janela "rolante" de ~5-6
# pregões (~1 semana) de histórico; não há parâmetro nesse form pra pedir
# histórico mais longo (confirmado lendo a docstring de obter_curva_pre,
# que já documentava essa limitação de outra investigação). Não dava pra
# calcular uma média real de "vários anos" sem inventar dado.
#
# FONTE REAL usada em vez disso: a taxa de juros real neutra que o PRÓPRIO
# Banco Central do Brasil declara no cenário de referência do seu
# Relatório de Política Monetária (RPM, trimestral) - "O BC também
# trabalha com uma taxa de juros real neutra de 5%", valor ESTÁVEL nos RPMs
# de 2026-Q1 (março), 2026-Q2 (junho) e 2026-Q3 (24/09/2026) - não é um
# número de um único trimestre nem citação de notícia isolada. Mesmo
# espírito de ERP_BRASIL acima: constante externa, documentada, aprovada
# por Rodrigo 1x, NUNCA recalculada por ticker. (Como referência cruzada,
# não usada na constante: a Instituição Fiscal Independente do Senado,
# nota técnica nº 63/dez-2026, agrega 25 medidas alternativas de juro
# neutro e encontra mediana ~6,1-6,2% - a posição OFICIAL do BC em 5,00% é
# a mais conservadora/baixa do conjunto, o que já reduz o risco de Ke sair
# artificialmente baixo.)
#
# USO: Rf normalizada (nominal) = (1 + IPCA Focus esperado) × (1 +
# TAXA_REAL_NEUTRA_BCB) − 1 - MESMA convenção de Fisher já usada pro teto
# macro de crescimento perpétuo (CRESCIMENTO_REAL_TETO_PADRAO abaixo),
# reaproveitando o MESMO IPCA Focus já buscado (zero fonte de dado nova,
# zero chamada de rede extra). Ver premissas_automaticas.py:_rf_normalizada.
# Ke automático passa a usar essa Rf normalizada, não mais a curva ANBIMA
# à vista - decisão de usar UMA ÚNICA taxa (não duas) pros 5 anos
# explícitos e pra perpetuidade do DCF, documentada na PR desta missão.
TAXA_REAL_NEUTRA_BCB = 0.05
TAXA_REAL_NEUTRA_BCB_FONTE = (
    "Banco Central do Brasil - Relatório de Política Monetária (RPM), cenário de referência"
)
TAXA_REAL_NEUTRA_BCB_DATA_BASE = (
    "5,00% a.a., estável nos RPMs de 2026-Q1 (março), 2026-Q2 (junho) e 2026-Q3 (24/09/2026)"
)

# --- Crescimento real (acima da inflação) usado como piso do teto macro
# de crescimento sustentável automático (ver premissas_automaticas.py) -
# ESCOLHA CONSERVADORA DOCUMENTADA, não um dado calculado: estimativas de
# crescimento real de longo prazo de uma economia madura/estável giram
# tipicamente entre 1,5% e 2,5% a.a.; 1,5% é o extremo conservador dessa
# faixa, escolhido de propósito pra nunca inflar o valor terminal
# automático de nenhum ticker. Rodrigo aprova esta escolha 1x.
CRESCIMENTO_REAL_TETO_PADRAO = 0.015

# --- Banda (± pontos percentuais) em torno do crescimento sustentável
# automático (g_base) usada pra montar os cenários otimista/pessimista
# automáticos do DCF e do modelo setorial - escolha simples e
# documentada (não um dado calculado), no mesmo espírito dos
# passos_wacc/passos_crescimento já usados em
# dcf.py:calcular_sensibilidade_dcf.
BANDA_CENARIOS_G_PP = 0.01

# --- Payout MÁXIMO (fração) pra considerar uma empresa de setor
# growth-prone (varejo/tecnologia/saúde, ver
# data/coordenador_central/valuation_setorial.py:_TERMOS_GROWTH_SETOR)
# elegível ao crescimento perpétuo travado pelo teto macro em vez do ROE
# atual - missão "metodologia dedicada pra commodity/growth" (2026-11-30,
# achado real de MGLU3, ver docs/auditoria-valuation-autonomo-
# cenarios-20261130.md). ESCOLHA DOCUMENTADA, não um dado calculado:
# 30% é um corte conservador - abaixo dele a empresa retém a maior parte
# do lucro (ou não distribui nada/payout negativo), sinal real de
# reinvestimento agressivo; acima dele, mesmo em setor growth-prone, a
# empresa já se comporta como uma distribuidora madura e o ROE × (1 −
# payout) continua sendo o sinal certo. Testado contra dado real de
# MGLU3 (2026-11-30): payout 22,95% < 30% → elegível.
PAYOUT_MAXIMO_GROWTH = 0.30

# --- Probabilidade atribuída a cada cenário do DCF/P-VP Gordon (Fase B,
# docs/auditoria-valuation-autonomo-cenarios-20261130.md, seção 4 e
# seção 5 "risco de falsa sensação de rigor estatístico") - usada só pra
# calcular o VALOR ESPERADO ponderado dos 3 cenários já calculados
# (Σ probabilidade_i × preço_alvo_i), nunca pra mudar o cálculo de
# nenhum cenário individual.
#
# DECISÃO DE PRODUTO JÁ TOMADA PELO RODRIGO (não é um dado calculado,
# não é uma calibração estatística, e NUNCA deve ser apresentada como
# tal): heurística FIXA 25/50/25 (pessimista/base/otimista) - mesmo
# espírito de transparência da banda simétrica ±1 p.p. que já existe
# pro crescimento perpétuo dos cenários (BANDA_CENARIOS_G_PP, acima).
# "Probabilidade" aqui é só o peso usado na média ponderada, não uma
# frequência observada nem uma distribuição calibrada contra dado real -
# qualquer exibição deste número na UI precisa rotular isso
# explicitamente (ver ui/visao_360_tab.py).
PROBABILIDADES_CENARIOS_DCF = {"pessimista": 0.25, "base": 0.50, "otimista": 0.25}

# --- Velocidade do letreiro animado da ticker tape (pixels por segundo) --
VELOCIDADES_TICKER_TAPE = {"LENTA": 25, "NORMAL": 50, "RAPIDA": 80}

# --- Janelas de retorno mostradas na linha compacta abaixo da cotacao ----
JANELAS_RETORNO = ["1D", "1S", "1M", "3M", "6M", "12M", "ANO"]

# --- Abas do app (chave interna = titulo exibido na navegacao) ----------
ABAS_DISPONIVEIS = ["VISÃO GERAL", "RADAR", "EQUITY", "MACRO", "RESEARCH", "NEWS", "CVM", "CALENDÁRIO", "TOP MERCADO", "MERCADO"]

# icone (so decorativo, sem nenhum significado funcional) por aba, usado
# no rotulo da navegacao principal (app.py) - CONFIG/SISTEMA nao entram em
# ABAS_DISPONIVEIS (ver comentario la em cima), por isso ficam aqui soltos.
#
# Sintaxe ":material/nome:" (nativa do st.segmented_control desde varias
# versoes atras) em vez de emoji/simbolo unicode solto: testado na pratica
# (2026-09-28) que o widget SO reconhece um emoji "de verdade" (ex: 🏛, ⚙)
# como icone de verdade (campo `content_icon` separado do texto) - simbolos
# geometricos obscuros (ex: ⊞, ▤) ficam colados no texto em vez de virar
# icone, o que dava um visual inconsistente (3 abas com icone "de verdade",
# 6 com simbolo grudado no rotulo). Icones Material sao SEMPRE tratados
# como content_icon de verdade (uniforme pra todas as abas) e vem
# monocromaticos (herdam a cor do texto via currentColor), o que combina
# muito mais com o terminal ambar/preto do que emoji colorido do sistema.
ICONES_SECAO = {
    "VISÃO GERAL": ":material/dashboard:",
    "RADAR": ":material/radar:",
    "EQUITY": ":material/trending_up:",
    "MACRO": ":material/public:",
    "RESEARCH": ":material/description:",
    "NEWS": ":material/feed:",
    "CVM": ":material/account_balance:",
    "CALENDÁRIO": ":material/event:",
    "TOP MERCADO": ":material/star:",
    "MERCADO": ":material/bar_chart:",
    "CONFIG": ":material/settings:",
    "SISTEMA": ":material/bolt:",
    "SAÚDE DOS DADOS": ":material/monitor_heart:",
    "USUÁRIOS": ":material/group:",
}

# --- E-mails com acesso a paineis de admin (DIAGNOSTICO DE FONTES, SISTEMA,
# SAUDE DOS DADOS) -----------------------------------------------------------
# repo publico: nao deixar e-mail pessoal fixo no codigo. Le
# st.secrets["admin"]["emails"] (lista); enquanto esse secret nao for
# configurado, cai pro fallback abaixo - o painel continua funcionando
# antes e depois da acao manual (ver AÇÕES MANUAIS PENDENTES em
# PROGRESSO.md pro bloco a colar em secrets.toml).
_EMAILS_ADMIN_PADRAO = ["rodrigo.costa.souza2005@gmail.com"]


def obter_emails_admin() -> list:
    try:
        import streamlit as st
        emails = st.secrets.get("admin", {}).get("emails")
        if emails:
            return list(emails)
    except Exception:
        pass
    return _EMAILS_ADMIN_PADRAO

# --- Groq: chave e modelo usados nos resumos por IA (research e news) --
# GROQ_MODELO_PADRAO e' o modelo verificado como disponivel na Groq nesta
# data; sobrescrevivel via st.secrets["groq"]["modelo"], util quando a
# Groq descontinuar de novo (ja aconteceu com o llama-3.1-8b-instant,
# trocado por este). reasoning_effort="low" nas chamadas: gpt-oss e'
# modelo de raciocinio, sem isso ele gasta boa parte do max_tokens
# "pensando" (campo message.reasoning) antes de responder e o resumo sai
# cortado no meio (visto na pratica no resumo de noticias).
GROQ_MODELO_PADRAO = "openai/gpt-oss-20b"
# Fallback (2026-10-01, resiliencia do Research): mesma conta/chave Groq,
# SEM credencial nova - so' um segundo modelo id. Util porque a Groq
# aplica rate limit/cota POR MODELO (nao por conta inteira): se o modelo
# principal esgotar a cota do free tier, o fallback (familia gpt-oss,
# so' maior - mesmo estilo de resposta) pode ainda ter cota livre.
# Testado manualmente nesta sessao (chamada real, resposta valida) antes
# de habilitar - ver data/research/resumir.py:_chamar_groq_com_fallback.
# Sobrescrevivel via st.secrets["groq"]["modelo_fallback"], mesmo padrao
# do modelo principal.
GROQ_MODELO_FALLBACK = "openai/gpt-oss-120b"
GROQ_REASONING_EFFORT = "low"
# --- Gemini: usado SO pra embeddings da busca semantica da MEMORIA DE
# RESEARCH (RAG, Fase C do Equity Research Library, 2026-10-30) - ver
# data/research/embeddings.py e obter_credenciais_gemini() abaixo. REST
# puro (so' `requests`, ja' dependencia do projeto - zero SDK novo),
# endpoint confirmado na doc oficial (ai.google.dev/api/embeddings):
# https://generativelanguage.googleapis.com/v1beta/models/{modelo}:embedContent,
# header de autenticacao `x-goog-api-key`. Dimensao fixa 768
# (`output_dimensionality` no payload) - precisa bater com o `vector(768)`
# de sql/research_embeddings.sql; mudar aqui sem migrar a coluna quebra a
# gravacao silenciosamente (payload com tamanho de vetor diferente da
# coluna). Sobrescrevivel via st.secrets["gemini"]["modelo"].
GEMINI_MODELO_EMBEDDING_PADRAO = "gemini-embedding-001"
GEMINI_EMBEDDING_DIMENSAO = 768
# 900, nao 400: o resumo do research virou um briefing de varias secoes
# (CONTEXTO/MERCADO/DRIVERS/IMPACTOS/ATENCAO, ate ~250 palavras no caso de
# Morning Call/research completo - ver data/research/resumir.py), nao
# cabe mais no orcamento antigo de 4 linhas; a folga extra (alem do texto
# em si) evita cortar a resposta no meio quando o modelo "pensa" antes de
# responder. data/news.py tem orcamento proprio (_MAX_TOKENS_RESUMO_NEWS),
# nao le esta constante.
GROQ_MAX_TOKENS = 900


def obter_modelo_groq_fallback() -> str:
    """Modelo de fallback (ver GROQ_MODELO_FALLBACK) - funcao separada de
    obter_credenciais_groq() de proposito: data/news.py ja' desempacota
    obter_credenciais_groq() como tupla de 2 (chave, modelo) - mudar pra
    3 quebraria essa chamada. st.secrets["groq"]["modelo_fallback"] pra
    sobrescrever, mesmo padrao do modelo principal."""
    try:
        import streamlit as st
        return st.secrets.get("groq", {}).get("modelo_fallback") or GROQ_MODELO_FALLBACK
    except Exception:
        return GROQ_MODELO_FALLBACK


def obter_credenciais_gemini() -> tuple:
    """(api_key, modelo) do Google Gemini, lidos num lugar so' - usado por
    data/research/embeddings.py pra gerar embeddings da busca semantica da
    MEMORIA DE RESEARCH (RAG, Fase C do Equity Research Library,
    2026-10-30). Groq (unico provedor de IA ja usado no projeto) NAO tem
    endpoint de embeddings - confirmado na documentacao oficial - por isso
    esta e' uma credencial NOVA, separada de obter_credenciais_groq().

    Mesmo padrao exato de obter_credenciais_groq(): api_key vem primeiro
    da variavel de ambiente GEMINI_API_KEY (tarefas externas sem
    Streamlit), com fallback pra st.secrets["gemini"]["api_key"]
    (configuracao do app Streamlit); nunca lanca excecao. api_key vem
    None se nao configurada em lugar nenhum - quem chama (gerar_embedding)
    trata isso como "busca semantica indisponivel", nunca quebra o app;
    a MEMORIA DE RESEARCH degrada pra busca so' lexical/estrutural."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip() or None
    modelo = None
    try:
        import streamlit as st
        secao_gemini = st.secrets.get("gemini", {})
        api_key = api_key or secao_gemini.get("api_key")
        modelo = secao_gemini.get("modelo")
    except Exception:
        pass
    return api_key, (modelo or GEMINI_MODELO_EMBEDDING_PADRAO)


def obter_credenciais_groq() -> tuple:
    """(api_key, modelo) do Groq, lidos num lugar so' - usado por
    data/research/resumir.py e data/news.py. api_key: variavel de
    ambiente GROQ_API_KEY (tarefas externas sem Streamlit, ex: GitHub
    Actions via coletor_local.py/pregerar_resumos_news), com fallback
    pra st.secrets["groq"]["api_key"] ou st.secrets["GROQ_API_KEY"] na
    raiz (configuracao do app Streamlit). modelo: st.secrets["groq"]
    ["modelo"] ou GROQ_MODELO_PADRAO. api_key vem None se nao
    configurada em lugar nenhum - quem chama mostra "resumo
    indisponível (GROQ_API_KEY não configurada)" e segue sem quebrar.

    Achado real 2026-10-15 (continuacao da auditoria de persistencia):
    esta funcao so' lia st.secrets - igual a data/supabase_client.py
    ANTES de ganhar o fallback de variavel de ambiente (ver
    obter_cliente() la', mesmo padrao aplicado aqui agora). Sem isso,
    pregerar_resumos_news no GitHub Actions gerava "25 gerado(s) agora"
    (nenhuma excecao, so' resumo=None silencioso) sem jamais conseguir
    uma api_key de verdade, mesmo que o secret GROQ_API_KEY estivesse
    configurado no repositorio - a variavel de ambiente passada pelo
    workflow nunca era lida."""
    api_key = os.getenv("GROQ_API_KEY", "").strip() or None
    modelo = None
    try:
        import streamlit as st
        secao_groq = st.secrets.get("groq", {})
        api_key = api_key or secao_groq.get("api_key") or st.secrets.get("GROQ_API_KEY")
        modelo = secao_groq.get("modelo")
    except Exception:
        pass
    return api_key, (modelo or GROQ_MODELO_PADRAO)


# --- Sintese de IA (Groq) no Comite de Investimentos - fluxo de producao
# (missao "PREGAO 2.3-B — fiacao real da sintese de IA no Comite",
# 2026-11-13). A auditoria anterior (docs/auditoria-comite-20261113.md)
# confirmou que data/coordenador_central/fluxos.py:analisar_ticker(
# sintese_ia=True) funciona de verdade (Groq real, nunca inventa numero),
# mas NENHUM caminho de producao (jobs/comite_noturno.py nem
# ui/coordenador_tab.py) passava esse parametro - a camada hibrida estava
# so' dormente.
#
# Esta missao fia o caminho de producao completo, mas MANTEM a ativacao
# real DESLIGADA por padrao (SINTESE_IA_COMITE_ATIVA_PADRAO = False) -
# ligar isso significa gastar cota real da Groq a cada rodada noturna
# (ate' 20 tickers/noite, 5 noites/semana) e/ou a cada clique manual do
# analista em "Analisar"; decisao de custo/produto que cabe ao Rodrigo
# decidir DEPOIS de ver a estimativa de consumo (ver corpo da PR), nunca
# a este agente decidir sozinho. Mesmo padrao de todo outro flag/
# credencial deste arquivo: variavel de ambiente primeiro (tarefas
# externas, ex: GitHub Actions), com fallback pra st.secrets - nunca
# lanca excecao, nunca presume "ativo" quando a config nao existe.
SINTESE_IA_COMITE_ATIVA_PADRAO = False
# Teto de TICKERS por rodada do Comite Noturno para os quais a sintese de
# IA e' solicitada (nao o numero de chamadas de rede - cada ticker com
# sintese_ia=True pode gerar 0, 1 ou 2 chamadas reais a Groq, ver
# data/coordenador_central/fluxos.py:_anexar_sintese_ia - 0 quando nenhuma
# das 2 condicoes de opt-in de cada sintese for atendida, ate 2 quando
# ambas forem). Existe pra limitar o pior caso de custo/latencia por
# rodada mesmo com a camada ativa, independente do LIMITE_TICKERS_RODADA
# geral (ver jobs/comite_noturno.py) que controla quantos tickers o
# Comite analisa no total (com ou sem IA).
MAX_SINTESES_IA_COMITE_POR_NOITE_PADRAO = 20


def sintese_ia_comite_ativa() -> bool:
    """True so' quando a ativacao real da camada hibrida de IA do Comite
    foi explicitamente ligada - variavel de ambiente
    SINTESE_IA_COMITE_ATIVA ("1"/"true"/"sim", case-insensitive) tem
    prioridade (tarefas externas, ex: GitHub Actions do Comite Noturno),
    com fallback pra st.secrets["comite"]["sintese_ia_ativa"] (bool, para
    quem roda via Streamlit Cloud). Padrao (nada configurado em lugar
    nenhum) e' SINTESE_IA_COMITE_ATIVA_PADRAO = False - jobs/
    comite_noturno.py e ui/coordenador_tab.py leem esta funcao antes de
    passar sintese_ia=True pra data/coordenador_central/fluxos.py:
    analisar_ticker, nunca um default hardcoded espalhado pelo codigo."""
    valor_env = os.getenv("SINTESE_IA_COMITE_ATIVA", "").strip().lower()
    if valor_env:
        return valor_env in ("1", "true", "sim", "yes", "on")
    try:
        import streamlit as st
        valor_secrets = st.secrets.get("comite", {}).get("sintese_ia_ativa")
        if valor_secrets is not None:
            return bool(valor_secrets)
    except Exception:
        pass
    return SINTESE_IA_COMITE_ATIVA_PADRAO


def limite_sinteses_ia_comite_por_noite() -> int:
    """Teto de tickers/rodada com sintese_ia solicitada (ver
    MAX_SINTESES_IA_COMITE_POR_NOITE_PADRAO) - variavel de ambiente
    MAX_SINTESES_IA_COMITE_POR_NOITE primeiro, st.secrets["comite"]
    ["max_sinteses_ia_por_noite"] como fallback, MAX_SINTESES_IA_COMITE_
    POR_NOITE_PADRAO quando nada configurado ou o valor configurado for
    invalido (nunca lanca por um valor mal formatado)."""
    valor_env = os.getenv("MAX_SINTESES_IA_COMITE_POR_NOITE", "").strip()
    if valor_env:
        try:
            return max(0, int(valor_env))
        except ValueError:
            pass
    try:
        import streamlit as st
        valor_secrets = st.secrets.get("comite", {}).get("max_sinteses_ia_por_noite")
        if valor_secrets is not None:
            return max(0, int(valor_secrets))
    except Exception:
        pass
    return MAX_SINTESES_IA_COMITE_POR_NOITE_PADRAO


def obter_credencial_x() -> str | None:
    """Bearer token da API do X (data/x_signals.py), lido num lugar so -
    mesmo padrao de obter_credenciais_groq() acima. Variavel de ambiente
    X_BEARER_TOKEN primeiro (tarefas externas sem Streamlit, ex: GitHub
    Actions), com fallback pra st.secrets["x"]["bearer_token"] ou
    st.secrets["X_BEARER_TOKEN"] na raiz. None se nao configurada em
    lugar nenhum - NUNCA retorna string vazia (quem chama trata None
    como "sem credencial", nunca tenta usar "" como token real).

    2026-10-30: nenhuma credencial configurada ainda neste projeto (ver
    data/x_signals.py:MOTIVO_INDISPONIVEL) - funcao existe pronta pra
    quando o Rodrigo aprovar orcamento/credencial nova, sem exigir
    nenhuma mudanca de codigo alem de configurar o secret."""
    token = os.getenv("X_BEARER_TOKEN", "").strip() or None
    try:
        import streamlit as st
        secao_x = st.secrets.get("x", {})
        token = token or secao_x.get("bearer_token") or st.secrets.get("X_BEARER_TOKEN")
    except Exception:
        pass
    return token or None

# --- Preferencias padrao (usuario novo ou banco fora do ar) -------------
PREFS_PADRAO = {
    "tema": "AMBAR",
    "densidade": "COMPACTA",
    "fonte": "M",
    "grafico_tipo": "CANDLE",
    "grafico_periodo_padrao": "6M",
    "mm20": True,
    "mm50": True,
    "mm200": False,
    "abas_visiveis": list(ABAS_DISPONIVEIS),
    "abas_conhecidas": list(ABAS_DISPONIVEIS),  # ver app.py: migracao automatica de abas novas
    "formato_numerico": "BR",
    "watchlist": list(TICKERS_PADRAO),
    "atualizacao_intervalo": 60,
    "ticker_tape_modo": "ANIMADO",
    "ticker_tape_velocidade": "NORMAL",
    "research_casas_ativas": ["genial", "genial_lives"],
    # Opt-in explicito pra receber o Morning Call por e-mail (ver
    # jobs/morning_call.py:_listar_assinantes e ui CONFIG, secao
    # NOTIFICACOES) - default DESLIGADO: sem essa flag true, nenhum
    # usuario (novo ou existente antes desta mudanca) recebe e-mail
    # automatico, nunca presume consentimento.
    "morning_call_email_ativo": False,
    # marca que o usuario JA' respondeu a oferta de inscricao (aceitou OU
    # recusou) - independente do valor de morning_call_email_ativo, serve
    # so' pra "ja perguntei, nao repetir" (ver app.py: banner de onboarding
    # e data/user_prefs.py:deve_oferecer_morning_call). Sem essa chave
    # separada, nao daria pra distinguir "nunca vi a pergunta" de "vi e
    # recusei" - os dois tem morning_call_email_ativo=False.
    "morning_call_email_perguntado": False,
    # Opt-in explicito pra receber alertas do Radar de Quedas por e-mail
    # (ver data/user_prefs.py:listar_assinantes_radar_quedas e ui/
    # radar_tab.py:render_preferencias) - mesmo padrao do Morning Call
    # acima, consentimento proprio e separado: default DESLIGADO, nenhum
    # usuario recebe alerta automatico sem ligar esta flag, e ligar o
    # Morning Call nunca liga o Radar (ou vice-versa).
    "radar_quedas_email_ativo": False,
    # ordem/visibilidade/tamanho dos paineis dentro de cada aba que adota
    # o sistema de paineis registrados (ver ui/paineis.py) -
    # {aba_id: [painel_id, ...]} pra ordem e tamanho, {aba_id: [painel_id
    # visivel, ...]} pra visibilidade. Aba ausente nos tres = usa o
    # padrao de registro (ordem/tamanho FULL/visivel) daquela aba.
    "ordem_paineis": {},
    "paineis_visiveis": {},
    "tamanho_paineis": {},
    # workspace modular (ui/workspace.py, MVP 2026-10-01, so' MERCADO por
    # enquanto): {aba_id: {painel_id: {"x":pct, "y":rem, "w":pct, "h":rem}}} -
    # x/w em % da largura do workspace (responsivo a redimensionar a
    # janela/sidebar), y/h em rem (ritmo vertical consistente com o resto
    # do app, escala com a preferencia de FONTE). Painel sem entrada aqui
    # usa o layout padrao empilhado (ver workspace.layout_efetivo) -
    # reaproveita ordem_paineis/paineis_visiveis de cima pra ordem e
    # visibilidade, so' posicao/tamanho livre e' novo.
    "layout_paineis_livre": {},
}

# --- Periodos intradiarios (candles de minutos, tratados a parte em
# data/prices.py:obter_historico_intraday - nao usam buffer/recorte por
# dias, o mecanismo dos periodos diarios/semanais abaixo) ---------------
PERIODOS_INTRADIARIOS = ["1D", "1S"]

# --- Periodos disponiveis no grafico de candles -------------------------
# rotulo -> (period do yfinance, interval do yfinance)
PERIODOS_GRAFICO = {
    "1M": ("1mo", "1d"),
    "3M": ("3mo", "1d"),
    "6M": ("6mo", "1d"),
    "1A": ("1y", "1d"),
    "5A": ("5y", "1wk"),
}

# rotulo -> (period maior buscado no yfinance, so pra ter historico
# suficiente e calcular MM20/MM50/MM200 desde o inicio do periodo exibido)
PERIODOS_BUFFER = {
    "1M": ("2y", "1d"),
    "3M": ("2y", "1d"),
    "6M": ("2y", "1d"),
    "1A": ("3y", "1d"),
    "5A": ("10y", "1wk"),
}


def formatar_numero(valor: float, casas: int = 2, formato: str = "BR") -> str:
    """Formata numero como 1.234,56 (BR) ou 1,234.56 (US)."""
    texto = f"{valor:,.{casas}f}"
    if formato == "BR":
        texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return texto


def formatar_valor_mercado(valor, formato: str = "BR", moeda: str = "BRL") -> str:
    """Valor de mercado compacto: 'R$ 660,6 bi' / 'R$ 45,2 mi' (BRL,
    default - comportamento igual a sempre) ou 'US$ 2,8 tri' etc pra
    `moeda="USD"` (ver config.info_ativo/PREFIXO_MOEDA - FASE 3, ativos
    EUA). '-' se None. NUNCA mistura moedas num mesmo numero - quem
    chama e' responsavel por passar a moeda certa do ativo (nao
    adivinha nem converte)."""
    prefixo = PREFIXO_MOEDA.get(moeda, moeda)
    if valor is None:
        return "—"
    # abs() na comparacao de faixa (achado real, 2026-10-30, ao adicionar
    # fluxo de caixa livre em ANALISES - campo que negativo e' comum,
    # diferente de valor_mercado que so' e' negativo por erro): um valor
    # negativo nunca batia >= 1_000_000 (ex: -2bi < 1mi) e caia no ultimo
    # branch sem compactar, saindo "R$ -2000000000" em vez de "-R$ 2,0 bi".
    magnitude = abs(valor)
    sinal = "-" if valor < 0 else ""
    if magnitude >= 1_000_000_000_000:
        return f"{sinal}{prefixo} {formatar_numero(magnitude / 1_000_000_000_000, 1, formato)} tri"
    if magnitude >= 1_000_000_000:
        return f"{sinal}{prefixo} {formatar_numero(magnitude / 1_000_000_000, 1, formato)} bi"
    if magnitude >= 1_000_000:
        return f"{sinal}{prefixo} {formatar_numero(magnitude / 1_000_000, 1, formato)} mi"
    return f"{sinal}{prefixo} {formatar_numero(magnitude, 0, formato)}"


def formatar_multiplo(valor, casas: int = 2, formato: str = "BR") -> str:
    """Formata um multiplo de valuation (P/L, P/VP): None vira '—' (dado
    ausente); valor <= 0 vira 'N.M.' (not meaningful) em vez do numero
    negativo cru - lucro ou patrimonio liquido negativo faz o multiplo
    perder sentido como medida de preco (nao e' "mais barato", e' so'
    nao comparavel), entao nao deve aparecer como se fosse um indicador
    normal (achado da auditoria de data sanity, 2026-09-30)."""
    if valor is None:
        return "—"
    if valor <= 0:
        return "N.M."
    return formatar_numero(valor, casas, formato)

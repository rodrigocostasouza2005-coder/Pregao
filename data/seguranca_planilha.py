# -*- coding: utf-8 -*-
"""Sanitização compartilhada contra injeção de fórmula CSV/Excel (OWASP
CSV/Formula Injection) - extraída de `ui/usuarios_tab.py:_celula_segura_csv`
(mitigação original, só pro CSV de Usuários) pra ser reaproveitada também
em `jobs/export_excel.py` sem duplicar a lógica em dois lugares que
poderiam divergir com o tempo.

Achado que motivou a extração (ALTO, ver
docs/auditoria-carteira-usuarios-excel-refresh-20261210.md, seção 1):
`jobs/export_excel.py` escreve texto de fonte externa (resumo gerado
pelo Comitê de Especialistas/IA, nome/recomendação/link de casas de
research) direto em célula do `.xlsx`, sem nenhuma sanitização. O
`openpyxl` classifica automaticamente qualquer string que COMECE com
"=" como fórmula (`cell.data_type == "f"`) - confirmado com payload
real (`=HYPERLINK(...)`, `=cmd|"/c calc"!A1`) passando pelas funções de
produção e saindo do arquivo gerado como fórmula viva, reforçado pelo
próprio módulo ligar `fullCalcOnLoad=True` (força recálculo ao abrir).
`ui/usuarios_tab.py` já tinha a mitigação certa pro CSV de e-mails
(onboarding com texto livre); esta extração só torna essa MESMA lógica
reutilizável por qualquer módulo que escreva texto de origem externa
numa planilha, sem reescrevê-la (e arriscar divergir) em cada lugar
novo.

Zero mudança de comportamento pra quem já usa (`ui/usuarios_tab.py`
continua delegando pra aqui, mesmo texto de entrada -> mesma saída)."""

PREFIXOS_FORMULA = ("=", "+", "-", "@")
CONTROLE_LIDER = ("\t", "\r")


def texto_seguro_formula(valor) -> str:
    """Neutraliza injeção de fórmula CSV/Excel: Excel/LibreOffice/Google
    Sheets tratam como FÓRMULA (executável ao abrir o arquivo) qualquer
    célula de texto que COMECE com =/+/-/@ (o trio clássico do OWASP
    CSV Injection, mais "=" - o vetor real confirmado contra o
    openpyxl, ver docstring do módulo). Mitigação padrão OWASP: prefixa
    com aspas simples (`'`), que faz o programa tratar o conteúdo como
    texto literal, nunca como fórmula.

    `texto.lstrip()` ANTES de checar o prefixo de fórmula: um espaço (ou
    outro caractere em branco) líder pode esconder o "=" de um
    `.startswith()` ingênuo (" =1+1" passaria batido sem o lstrip).
    `\t`/`\r` líderes são checados SEPARADAMENTE, antes do lstrip,
    porque os dois também contam como prefixo perigoso por si só
    (interpretados por alguns leitores de CSV como delimitador/início
    de registro), independente do que vier depois."""
    texto = str(valor)
    if texto.startswith(CONTROLE_LIDER) or texto.lstrip().startswith(PREFIXOS_FORMULA):
        return "'" + texto
    return texto

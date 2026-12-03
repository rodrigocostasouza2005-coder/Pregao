# -*- coding: utf-8 -*-
"""Teste de regressao do guard de SQL destrutivo em
`scripts/aplicar_migracao_sql.py` (revisao independente da PR #396,
2026-12-01).

A checagem antiga usava substring literal lowercase ("drop table" in
texto_lower, etc.) e uma lista incompleta de padroes. A revisao testou de
verdade com `--dry-run` e confirmou 3 bypasses reais (SQL que deveria ser
recusado mas passava pelo guard):

1. `ALTER TABLE foo DROP COLUMN bar;` - nao tem a substring "drop table".
2. `DROP INDEX idx_foo;` - idem, nao tem "drop table"/"truncate"/"delete from".
3. `DROP\n  TABLE foo;` - quebra de linha entre as palavras quebra a
   substring literal "drop table".

Este arquivo fixa os 3 bypasses (devem passar a ser recusados) e confirma
que o que ja funcionava antes continua funcionando: DROP TABLE simples,
TRUNCATE, DELETE FROM e a marca de override `-- permite-destrutivo`.
Cobre tambem o caso inverso (nao descoberto pela revisao, mas que a
correcao implica): DROP/DELETE comentado (documentacao morta) nao deve
ser recusado, e DROP TRIGGER (idiomatico/idempotente, usado de verdade em
sql/schema.sql e sql/coletores_status.sql) nunca deve cair no guard."""

import pytest

from scripts.aplicar_migracao_sql import PASTA_SQL, _ler_migracao

# _ler_migracao exige que o caminho esteja dentro de sql/ (1o guard, nao
# testado aqui de proposito - ja' coberto pelo comportamento existente).
# Usamos um arquivo temporario de verdade dentro de sql/ pra exercitar o
# 2o guard (comando destrutivo) fim-a-fim, igual o uso real via CLI.
_ARQUIVO_TMP = PASTA_SQL / "_teste_guard_destrutivo_tmp.sql"


@pytest.fixture(autouse=True)
def _limpar_arquivo_tmp():
    yield
    if _ARQUIVO_TMP.exists():
        _ARQUIVO_TMP.unlink()


def _recusado(sql_texto: str) -> bool:
    _ARQUIVO_TMP.write_text(sql_texto, encoding="utf-8")
    try:
        _ler_migracao(_ARQUIVO_TMP)
        return False
    except SystemExit:
        return True


# --- os 3 bypasses que a revisao achou (devem passar a ser recusados) ----

def test_alter_table_drop_column_e_recusado():
    assert _recusado("ALTER TABLE foo DROP COLUMN bar;")


def test_drop_index_e_recusado():
    assert _recusado("DROP INDEX idx_foo;")


def test_drop_table_com_quebra_de_linha_e_recusado():
    assert _recusado("DROP\n  TABLE foo;")


# --- cobertura ampliada (pedida explicitamente, mesma categoria dos 3) ---

def test_drop_schema_e_recusado():
    assert _recusado("DROP SCHEMA publico;")


def test_drop_view_e_recusado():
    assert _recusado("DROP VIEW minha_view;")


def test_drop_function_e_recusado():
    assert _recusado("DROP FUNCTION minha_funcao();")


# --- o que ja funcionava antes continua funcionando -----------------------

def test_drop_table_simples_continua_recusado():
    assert _recusado("DROP TABLE foo;")


def test_truncate_continua_recusado():
    assert _recusado("TRUNCATE foo;")


def test_delete_from_continua_recusado():
    assert _recusado("DELETE FROM foo WHERE id=1;")


def test_marca_permite_destrutivo_continua_liberando():
    sql_texto = "-- permite-destrutivo\nDROP TABLE foo;"
    assert _recusado(sql_texto) is False
    # confirma que o texto devolvido e' o SQL de verdade (nao um stub)
    _ARQUIVO_TMP.write_text(sql_texto, encoding="utf-8")
    assert _ler_migracao(_ARQUIVO_TMP) == sql_texto


def test_migration_aditiva_simples_passa_sem_marca():
    assert _recusado("create table if not exists foo (id serial primary key);") is False


# --- casos que a correcao precisa manter corretos (nao descobertos pela
# revisao, mas decorrentes da mesma correcao) -------------------------------

def test_drop_table_comentado_nao_e_recusado():
    # documentacao morta ("se precisar remover, descomente") - varias
    # migrations reais do projeto (sql/research.sql, sql/carteira_recomendada.sql,
    # sql/ia_hibrida_execucoes.sql, sql/research_recomendacoes_historico.sql,
    # sql/research_indices_persistencia.sql) tem isso hoje; nao e' SQL que
    # vai executar, entao nao deve acionar o guard.
    sql_texto = "create table if not exists foo (id serial);\n-- drop table if exists foo;\n"
    assert _recusado(sql_texto) is False


def test_drop_trigger_nao_e_recusado():
    # padrao idiomatico real e idempotente (Postgres nao tem "create
    # trigger if not exists"), usado de verdade em sql/schema.sql e
    # sql/coletores_status.sql - nunca deve cair no guard (nao perde dado).
    sql_texto = (
        "drop trigger if exists trg_foo_updated_at on foo;\n"
        "create trigger trg_foo_updated_at before update on foo "
        "for each row execute function tocar_updated_at();\n"
    )
    assert _recusado(sql_texto) is False


# --- nenhuma migration REAL do projeto e' bloqueada por engano pelo guard
# ampliado (pedido explicito da missao) -------------------------------------

@pytest.mark.parametrize("caminho_sql", sorted(PASTA_SQL.glob("*.sql")), ids=lambda p: p.name)
def test_migrations_reais_do_projeto_passam_no_guard(caminho_sql):
    # todas as migrations de sql/*.sql deste projeto sao aditivas (nenhuma
    # tem/precisa da marca -- permite-destrutivo) - _ler_migracao so' deve
    # levantar SystemExit se o guard ampliado introduziu um falso positivo.
    _ler_migracao(caminho_sql)  # nao deve levantar SystemExit

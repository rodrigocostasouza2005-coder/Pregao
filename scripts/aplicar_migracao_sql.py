# -*- coding: utf-8 -*-
"""Aplica uma migration SQL (DDL aditivo, de `sql/*.sql`) direto no Postgres
do Supabase via conexao de banco - NUNCA via PostgREST/supabase-py (aquele
cliente, o mesmo usado por `data/supabase_client.obter_cliente`, so' fala
CRUD em tabelas/views/funcoes que ja existem; nao executa DDL arbitrario de
forma alguma, com nenhuma chave).

## Contexto do achado (auditoria 2026-12-01, docs/auditoria-research-news-20261201.md secao 2.1)

`sql/research_itens_historico.sql` foi proposta na auditoria de arquitetura
de 2026-11-12 e nunca foi aplicada em producao. Toda vez que uma casa de
research republica um relatorio no mesmo link com titulo/data revisados,
`data/research/store.py:_versionar_antes_do_upsert` tenta arquivar a versao
anterior e falha 100% das vezes (tabela nao existe) - antes desta correcao,
isso morria so' num `print()` no console, sem nenhum rastro em Saude dos
Dados.

Este script existe pra isso parar de depender de alguem colar SQL manualmente
no painel do Supabase - o dono do projeto recusa explicitamente esse passo
manual, mesmo quando o DDL e' seguro (aditivo, sem DROP/perda de dado). A
aplicacao passa a ser codigo versionado neste repositorio, revisavel em PR
como qualquer outra mudanca, e repetivel (todas as migrations deste projeto
usam `create table if not exists`/`create index if not exists` - idempotente,
seguro rodar de novo por engano).

## Credencial necessaria (DIFERENTE da SUPABASE_SECRET_KEY que o app usa)

`SUPABASE_SECRET_KEY` (ver `data/supabase_client.py`) e' uma chave da API
PostgREST (`sb_secret_...` ou JWT `service_role`) - mesmo tendo "secret" no
nome e bypass de RLS, ela NUNCA executa DDL (CREATE/ALTER/DROP TABLE); o
PostgREST so' expoe CRUD nas tabelas que ja existem no schema cache dele.

Executar DDL de verdade exige uma CONEXAO DIRETA ao Postgres, com a
connection string de banco (Supabase > Settings > Database > "Connection
string" > URI, formato `postgresql://postgres.<ref>:<senha>@<host>:5432/postgres`
ou o pooler em :6543) - lida aqui da variavel de ambiente `SUPABASE_DB_URL`,
nunca de um argumento de linha de comando (evita a senha aparecer em
history/ps/logs) e NUNCA logada/impressa por este script.

Sem essa variavel configurada (e' o caso de qualquer worktree isolado deste
projeto, que so' tem - quando tem - `SUPABASE_URL`/`SUPABASE_SECRET_KEY`),
o script recusa e explica exatamente o que falta - nunca inventa sucesso,
nunca tenta nenhum atalho via PostgREST que pareceria funcionar e nao
funcionaria de verdade.

## Uso

    python scripts/aplicar_migracao_sql.py sql/research_itens_historico.sql
    python scripts/aplicar_migracao_sql.py sql/research_itens_historico.sql --dry-run

## Seguranca

- So' aceita arquivos DENTRO de `sql/` deste repositorio (nunca uma string
  SQL arbitraria por argumento) - o que roda e' sempre algo ja versionado e
  revisado em PR, nunca algo digitado na hora.
- Roda o arquivo inteiro numa UNICA transacao (BEGIN...COMMIT via
  `with conexao:`) - se qualquer comando do arquivo falhar, nada fica
  aplicado pela metade (ROLLBACK automatico do psycopg2).
- Recusa arquivos que contenham DROP TABLE/DROP COLUMN (via ALTER TABLE)/
  DROP INDEX/DROP SCHEMA/DROP VIEW/DROP FUNCTION/TRUNCATE/DELETE FROM a menos
  que o arquivo tenha a marca literal `-- permite-destrutivo`. Nenhuma
  migration deste projeto hoje precisa disso (todas sao aditivas) - o guard
  fica aqui so' pra este script nunca virar, por acidente, um vetor de
  apagar dado real por um `sql/*.sql` futuro mal revisado. A deteccao usa
  regex tolerante a espaco/quebra de linha entre as palavras (ex.:
  `DROP\n  TABLE` cai no guard igual a `DROP TABLE`) e ignora comentario SQL
  (`-- ...`) - um `-- drop table if exists ...` documentado como referencia
  futura (varias migrations deste projeto tem isso de proposito) nao e' um
  DROP TABLE que vai executar de verdade. Nao usa um padrao generico
  "DROP qualquer-coisa": `DROP TRIGGER ... ; CREATE TRIGGER ...` e' um
  padrao idiomatico real e idempotente (Postgres nao tem "CREATE TRIGGER IF
  NOT EXISTS") ja usado em `sql/schema.sql`/`sql/coletores_status.sql` pra
  recriar trigger sem perder dado nenhum - um catch-all quebraria essas
  migrations aditivas reais.
- `--dry-run` so' imprime o SQL que seria executado e sai, sem importar
  psycopg2 nem tentar nenhuma conexao.

## O que este agente NAO fez

Este script foi escrito mas **nao foi executado** contra producao nesta
sessao: este worktree nao tem `SUPABASE_DB_URL` (nem `SUPABASE_SECRET_KEY`)
configurada - confirmado antes de escrever este arquivo. `sql/research_itens_
historico.sql` continua PROPOSTA, nao aplicada. Ver a PR desta mudanca pro
que falta pra aplicar de verdade.
"""
import argparse
import re
import sys
from pathlib import Path

try:  # pragma: no cover - so' evita mojibake ao imprimir acento no console
    # do Windows (cp1252 por padrao); nao existe em todo ambiente/versao.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

RAIZ = Path(__file__).resolve().parent.parent
PASTA_SQL = RAIZ / "sql"

# Achado da revisao independente da PR #396 (2026-12-01): a checagem antiga
# usava substring literal ("drop table" in texto_lower), o que deixava
# passar "ALTER TABLE foo DROP COLUMN bar" (nao tem a substring "drop
# table"), "DROP INDEX idx_foo" (idem) e "DROP\n  TABLE foo" (quebra de
# linha entre as palavras quebra a substring literal). Os padroes abaixo
# usam regex com \s+ entre as palavras pra nao depender de espaco simples.
#
# De proposito NAO inclui um padrao generico "drop\s+\w+" pra pegar
# qualquer DROP: testado contra as migrations reais deste projeto
# (sql/*.sql), "DROP TRIGGER IF EXISTS ... ; CREATE TRIGGER ..." e' um
# padrao idiomatico real e idempotente (Postgres nao tem "CREATE TRIGGER IF
# NOT EXISTS") usado em sql/schema.sql e sql/coletores_status.sql pra
# recriar trigger sem apagar nenhum dado - um catch-all pegaria esse caso
# legitimo e quebraria migrations aditivas reais por engano. A lista
# explicita abaixo cobre as formas de perda de dado/schema que de fato
# importam.
_PADROES_DESTRUTIVOS = (
    r"drop\s+table",
    r"drop\s+column",  # via ALTER TABLE ... DROP COLUMN
    r"drop\s+index",
    r"drop\s+schema",
    r"drop\s+view",
    r"drop\s+function",
    r"truncate",
    r"delete\s+from",
)
_MARCA_PERMITE_DESTRUTIVO = "-- permite-destrutivo"

_RE_COMENTARIO_BLOCO_SQL = re.compile(r"/\*.*?\*/", re.DOTALL)
_RE_COMENTARIO_LINHA_SQL = re.compile(r"--.*")


def _sem_comentarios_sql(texto_lower: str) -> str:
    """Remove comentario SQL (`-- resto da linha` e `/* bloco */`) do texto
    (ja em lowercase) antes de procurar comando destrutivo - varias
    migrations deste projeto documentam um DROP TABLE/DELETE FROM comentado
    como referencia futura (ex.: sql/research.sql, sql/carteira_recomendada.sql);
    isso nao e' SQL que vai executar de verdade, entao nao deve acionar o
    guard. A marca `-- permite-destrutivo` continua sendo procurada no texto
    ORIGINAL (com comentario), nao neste texto filtrado."""
    sem_bloco = _RE_COMENTARIO_BLOCO_SQL.sub(" ", texto_lower)
    return _RE_COMENTARIO_LINHA_SQL.sub("", sem_bloco)


def _ler_migracao(caminho: Path) -> str:
    """Le o arquivo de migration, com os 2 guards de seguranca (dentro de
    sql/, sem comando destrutivo sem a marca explicita) - levanta
    SystemExit (nunca uma excecao generica) com a explicacao exata do que
    foi recusado e por que."""
    caminho_absoluto = caminho.resolve()
    if PASTA_SQL != caminho_absoluto and PASTA_SQL not in caminho_absoluto.parents:
        raise SystemExit(
            f"Recusado: {caminho} nao esta dentro de {PASTA_SQL} - este script so' "
            "aplica migrations versionadas no repositorio (sql/*.sql), nunca SQL "
            "arbitrario passado por argumento."
        )
    if not caminho_absoluto.is_file():
        raise SystemExit(f"Arquivo nao encontrado: {caminho_absoluto}")
    texto = caminho_absoluto.read_text(encoding="utf-8")
    texto_lower = texto.lower()
    tem_marca = _MARCA_PERMITE_DESTRUTIVO in texto_lower
    texto_executavel = _sem_comentarios_sql(texto_lower)
    if not tem_marca and any(
        re.search(padrao, texto_executavel) for padrao in _PADROES_DESTRUTIVOS
    ):
        raise SystemExit(
            f"Recusado: {caminho} contem um comando destrutivo (DROP TABLE/DROP COLUMN/"
            "DROP INDEX/DROP SCHEMA/DROP VIEW/DROP FUNCTION/TRUNCATE/DELETE FROM) fora de "
            f"comentario e nao tem a marca '{_MARCA_PERMITE_DESTRUTIVO}' no arquivo - "
            "revise manualmente antes de adicionar essa marca de proposito. Nenhuma "
            "migration deste projeto hoje precisa disso (todas sao aditivas)."
        )
    return texto


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("arquivo_sql", help="Caminho de um arquivo .sql dentro de sql/ a aplicar")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="So' imprime o SQL que seria executado e sai, sem conectar a nada",
    )
    args = parser.parse_args(argv)

    caminho = Path(args.arquivo_sql)
    sql = _ler_migracao(caminho)

    if args.dry_run:
        print(f"--- DRY RUN: SQL que seria executado de {caminho} ---")
        print(sql)
        print("--- fim do dry run (nenhuma conexao foi aberta) ---")
        return 0

    try:
        import psycopg2
    except ImportError:
        print(
            "ERRO: psycopg2 nao esta instalado neste ambiente. Instale com "
            "'pip install psycopg2-binary' pra RODAR este script - de proposito nao "
            "esta em requirements.txt do projeto (e' uma dependencia so' de ops/migration, "
            "nao do app em si; nao faz sentido aumentar a superficie de deploy do "
            "Streamlit Cloud por um script que roda raramente e manualmente).",
            file=sys.stderr,
        )
        return 1

    import os
    db_url = os.getenv("SUPABASE_DB_URL", "").strip()
    if not db_url:
        print(
            "ERRO: SUPABASE_DB_URL nao configurada. E' a CONNECTION STRING direta do "
            "Postgres (Supabase > Settings > Database > 'Connection string' > URI) - "
            "DIFERENTE de SUPABASE_SECRET_KEY (aquela e' so' a chave da API PostgREST, "
            "nunca executa DDL). Configure como variavel de ambiente/secret (nunca em "
            "arquivo versionado) e rode de novo.",
            file=sys.stderr,
        )
        return 1

    print(f"Aplicando {caminho} ...")
    conexao = psycopg2.connect(db_url)
    try:
        with conexao:
            with conexao.cursor() as cursor:
                cursor.execute(sql)
        print(f"OK: {caminho} aplicado com sucesso (transacao commitada).")
        return 0
    except Exception as exc:
        print(f"ERRO: aplicar {caminho} falhou, nada foi commitado (rollback automatico): {exc!r}", file=sys.stderr)
        return 1
    finally:
        conexao.close()


if __name__ == "__main__":
    sys.exit(main())

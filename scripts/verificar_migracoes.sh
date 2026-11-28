#!/usr/bin/env bash
# Verifica as migrações num PostgreSQL 16 de verdade (local ou o service container do CI).
#
# Uso: POSTGRES_URL=postgresql+psycopg://postgres:senha@127.0.0.1:5432 scripts/verificar_migracoes.sh
#      (superusuário de um servidor descartável, sem o nome do banco; o script cria as roles do Nivelo)
#
# 1. Banco "nivelo_alembic": roles e schemas (db/postgres/10_roles_e_schemas.sql), alembic upgrade
#    head nos dois serviços como nivelo_migracao; a segunda execução não pode aplicar nada;
#    downgrade -1 da baseline e upgrade de novo.
# 2. Banco "nivelo_sql": roles e schemas e só os db/0*.sql, em ordem; depois o alembic não pode
#    ter nada a aplicar (as tabelas de versão batem).
# 3. Os dois bancos precisam ter o mesmo esquema: colunas, índices, constraints, políticas de RLS
#    e GRANTs.
# 4. Se existir, aplica o db/900_seed_dev.sql no "nivelo_sql" duas vezes (seed idempotente).
set -euo pipefail

: "${POSTGRES_URL:?defina POSTGRES_URL, ex.: postgresql+psycopg://postgres:senha@127.0.0.1:5432}"
POSTGRES_URL="${POSTGRES_URL%/}"
raiz="$(cd "$(dirname "$0")/.." && pwd)"
py="${PYTHON:-$raiz/.venv/bin/python}"
export SECRET_KEY=verificacao

passo() { printf '\n== %s\n' "$*"; }

como() {  # como <banco> <role>: URL de superusuário que entra com a role da aplicação
  printf '%s/%s?options=-c%%20role%%3D%s' "$POSTGRES_URL" "$1" "$2"
}

recriar() {  # banco vazio, com as roles e os schemas do Nivelo
  "$py" - "$POSTGRES_URL" "$1" "$raiz/db/postgres/10_roles_e_schemas.sql" <<'PY'
import sys
from pathlib import Path
from sqlalchemy import create_engine
url, banco, inicio = sys.argv[1], sys.argv[2], Path(sys.argv[3])
with create_engine(f"{url}/postgres", isolation_level="AUTOCOMMIT").connect() as conn:
    conn.exec_driver_sql(f"DROP DATABASE IF EXISTS {banco} WITH (FORCE)")
    conn.exec_driver_sql(f"CREATE DATABASE {banco}")
with create_engine(f"{url}/{banco}").begin() as conn:
    conn.connection.cursor().execute(inicio.read_text(encoding="utf-8"))
PY
}

alembic_em() {  # alembic_em <banco> <pasta> <args...>
  local banco="$1" pasta="$2"; shift 2
  (cd "$raiz/$pasta" && MIGRACAO_DATABASE_URL="$(como "$banco" nivelo_migracao)" \
    DATABASE_URL="$(como "$banco" nivelo_migracao)" "$py" -m alembic "$@" 2>&1)
}

sem_mudancas() {  # falha se o alembic aplicou algo
  if grep -q "Running upgrade"; then echo "ERRO: havia revisão pendente" >&2; exit 1; fi
}

passo "1. Alembic do zero (nivelo_alembic)"
recriar nivelo_alembic
for pasta in auth-service backend; do alembic_em nivelo_alembic "$pasta" upgrade head | grep "Running upgrade" | sed 's/.*Running/  Running/'; done
for pasta in auth-service backend; do alembic_em nivelo_alembic "$pasta" upgrade head | sem_mudancas; done
echo "  segunda execução: nada a aplicar"
for pasta in backend auth-service; do alembic_em nivelo_alembic "$pasta" downgrade -1 | grep "Running downgrade" | sed 's/.*Running/  Running/'; done
for pasta in auth-service backend; do alembic_em nivelo_alembic "$pasta" upgrade head | grep "Running upgrade" | sed 's/.*Running/  Running/'; done

passo "2. Só os db/0*.sql (nivelo_sql)"
recriar nivelo_sql
(cd "$raiz/backend" && "$py" -m app.shared.infrastructure.scripts_sql "$(como nivelo_sql nivelo_migracao)" "$raiz"/db/0*.sql)
for pasta in auth-service backend; do alembic_em nivelo_sql "$pasta" upgrade head | sem_mudancas; done
echo "  alembic depois dos .sql: nada a aplicar"

passo "3. Mesmo esquema nos dois bancos"
"$py" - "$POSTGRES_URL" <<'PY'
import sys
from sqlalchemy import create_engine
url = sys.argv[1]
esquemas = "('api', 'auth')"
consultas = {
    "colunas": "SELECT table_schema, table_name, column_name, data_type, character_maximum_length,"
               f" is_nullable, column_default FROM information_schema.columns WHERE table_schema IN {esquemas}",
    "indices": f"SELECT schemaname, tablename, indexname, indexdef FROM pg_indexes WHERE schemaname IN {esquemas}",
    "constraints": "SELECT n.nspname, t.relname, c.conname, pg_get_constraintdef(c.oid) FROM pg_constraint c"
                   " JOIN pg_class t ON t.oid = c.conrelid JOIN pg_namespace n ON n.oid = t.relnamespace"
                   f" WHERE n.nspname IN {esquemas}",
    "politicas": f"SELECT schemaname, tablename, policyname, qual, with_check FROM pg_policies WHERE schemaname IN {esquemas}",
    "rls": "SELECT n.nspname, c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
           f" JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname IN {esquemas} AND c.relkind = 'r'",
    "grants": "SELECT table_schema, table_name, grantee, privilege_type FROM information_schema.role_table_grants"
              f" WHERE table_schema IN {esquemas} AND left(grantee, 6) = 'nivelo'",
}
resultados = {}
for banco in ("nivelo_alembic", "nivelo_sql"):
    with create_engine(f"{url}/{banco}").connect() as conn:
        resultados[banco] = {nome: set(conn.exec_driver_sql(sql).fetchall()) for nome, sql in consultas.items()}
for nome in consultas:
    a, b = resultados["nivelo_alembic"][nome], resultados["nivelo_sql"][nome]
    if a != b:
        print(f"ERRO: {nome} diferentes\n  só no alembic: {sorted(a - b)[:5]}\n  só no sql: {sorted(b - a)[:5]}")
        sys.exit(1)
    print(f"  {nome}: {len(a)} iguais")
PY

if [ -f "$raiz/db/900_seed_dev.sql" ]; then
  passo "4. Seed de desenvolvimento, duas vezes (nivelo_sql)"
  for _ in 1 2; do
    (cd "$raiz/backend" && "$py" -m app.shared.infrastructure.scripts_sql "$(como nivelo_sql nivelo_migracao)" "$raiz/db/900_seed_dev.sql")
  done
  "$py" - "$POSTGRES_URL/nivelo_sql" <<'PY'
import sys
from sqlalchemy import create_engine
esperado = {"auth.empresas": 2, "auth.usuarios": 6, "auth.vinculos": 6, "api.assinaturas": 2, "api.obras": 2,
            "api.obra_membros": 4, "api.diarios": 3, "api.ocorrencias": 1, "api.comentarios": 1}
with create_engine(sys.argv[1]).connect() as conn:  # superusuário: conta sem RLS
    contagem = {t: conn.exec_driver_sql(f"SELECT COUNT(*) FROM {t}").scalar() for t in esperado}
print("  linhas:", contagem)
if contagem != esperado:
    print(f"ERRO: esperado {esperado}")
    sys.exit(1)
PY
fi

passo "OK: migrações verificadas"

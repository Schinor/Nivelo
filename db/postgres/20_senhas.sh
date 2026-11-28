#!/bin/bash
# Define as senhas das roles do Nivelo a partir de variáveis (nunca no repositório).
# Roda depois de 10_roles_e_schemas.sql no primeiro boot do container do PostgreSQL.
set -euo pipefail

for par in \
  nivelo_migracao:NIVELO_MIGRACAO_SENHA \
  nivelo_api:NIVELO_API_SENHA \
  nivelo_api_sistema:NIVELO_API_SISTEMA_SENHA \
  nivelo_auth:NIVELO_AUTH_SENHA; do
  role="${par%%:*}"
  variavel="${par#*:}"
  senha="${!variavel:?defina $variavel}"
  # A variável do psql (:'senha') escapa a senha; o PostgreSQL 16 guarda em scram-sha-256
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v senha="$senha" \
    <<<"ALTER ROLE $role PASSWORD :'senha';" >/dev/null
done
echo "nivelo: senhas das roles definidas"

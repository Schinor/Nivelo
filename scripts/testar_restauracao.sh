#!/usr/bin/env bash
# Restaura um dump do PostgreSQL num container temporário e confere as tabelas principais
# (docs/BACKUP.md). Não toca no banco de produção.
#
#   scripts/testar_restauracao.sh [arquivo.dump]     # padrão: o diário mais novo de $BACKUP_DIR
#
# Imprime a contagem de linhas de cada tabela principal; compare com a do banco de produção
# (o comando para isso está no fim da saída).
set -euo pipefail

cd "$(dirname "$0")/.."
. scripts/carregar_env.sh
BACKUP_DIR="${BACKUP_DIR:-/opt/nivelo/backups}"
dump="${1:-$(find "$BACKUP_DIR/diario" -maxdepth 1 -name 'nivelo-*.dump' | sort -r | head -1)}"
[ -n "$dump" ] || { echo "nenhum dump em $BACKUP_DIR/diario" >&2; exit 1; }
nome="nivelo-restauracao-$$"
tabelas="auth.usuarios auth.empresas auth.vinculos api.obras api.diarios api.diario_fotos api.assinaturas api.outbox"

echo "restaurando $dump em $nome"
docker run -d --rm --name "$nome" -e POSTGRES_PASSWORD=restauracao -e POSTGRES_DB=restaurado postgres:16.15 > /dev/null
trap 'docker stop "$nome" > /dev/null' EXIT
until docker exec "$nome" pg_isready -U postgres -d restaurado -q; do sleep 1; done
sleep 2
# As roles do Nivelo precisam existir para os GRANTs e as políticas voltarem iguais
docker exec -i "$nome" psql -q -v ON_ERROR_STOP=1 -U postgres -d restaurado < db/postgres/10_roles_e_schemas.sql
docker exec -i "$nome" pg_restore -U postgres -d restaurado --exit-on-error --clean --if-exists < "$dump"

contar() {  # contar <container> <banco>: "tabela linhas", sem RLS (superusuário)
  for t in $tabelas; do
    printf '%s %s\n' "$t" "$(docker exec "$1" psql -tA -U postgres -d "$2" -c "SELECT count(*) FROM $t")"
  done
}
echo "== linhas no restaurado"
contar "$nome" restaurado
cat <<'FIM'

Compare com a produção (mesma hora do dump, fora o que mudou depois dele):
  docker compose exec -T postgres psql -tA -U postgres -d nivelo -c "SELECT count(*) FROM api.obras"
FIM
